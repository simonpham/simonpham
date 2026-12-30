"""Draws the two stats cards in the README, in light and dark, from GitHub and WakaTime.

Needs only Python. GH_TOKEN and WAKATIME_API_KEY come from the environment.
If one service fails, its last card stays as it was and the other is still updated.
Letters are drawn as shapes (glyphs.json), because GitHub can block fonts in SVG files.
"""
import base64, json, os, sys, time, urllib.error, urllib.request
from pathlib import Path

HERE = Path(__file__).parent
OUT = Path(os.environ.get("CARDS_OUT", HERE.parent / "assets/stats"))
USER = "simonpham"
FONTS = json.loads((HERE / "glyphs.json").read_text())
THEMES = {
    "light": dict(back="#fbf3e4", ink="#3a1a12", soft="#7d6152", main="#d9541f", faint="#ecdcc3"),
    "dark": dict(back="#1d1613", ink="#fbf3e4", soft="#b9a596", main="#ee7a45", faint="#3b2d26"),
}


def fetch(url, headers, body=None):
    for attempt in range(3):
        try:
            request = urllib.request.Request(url, body and json.dumps(body).encode(), {"User-Agent": "readme-cards", **headers})
            with urllib.request.urlopen(request, timeout=20) as response:
                return json.load(response)
        except OSError as error:
            if attempt == 2:
                why = error.read(300).decode(errors="replace") if isinstance(error, urllib.error.HTTPError) else ""
                raise RuntimeError(f"{error} {why}") from error
            time.sleep(3 * (attempt + 1))


# ---- data ----
def github():
    headers = {"Authorization": f"Bearer {os.environ['GH_TOKEN']}", "Accept": "application/vnd.github+json"}
    query = """query($login: String!) { user(login: $login) {
      pullRequests { totalCount } issues { totalCount }
      repositoriesContributedTo(contributionTypes: [COMMIT, ISSUE, PULL_REQUEST, REPOSITORY]) { totalCount }
      repositories(first: 100, ownerAffiliations: OWNER, orderBy: {field: STARGAZERS, direction: DESC}) { nodes { stargazerCount } }
      contributionsCollection { contributionCalendar { totalContributions weeks { contributionDays { contributionCount } } } } } }"""
    reply = fetch("https://api.github.com/graphql", headers, {"query": query, "variables": {"login": USER}})
    if reply.get("errors"):
        raise RuntimeError(reply["errors"])
    user = reply["data"]["user"]
    for _ in range(4):
        commits = fetch(f"https://api.github.com/search/commits?q=author:{USER}&per_page=1", headers)
        if not commits["incomplete_results"]:
            break
        time.sleep(5)   # the search ran out of time and counted only a part
    else:
        raise RuntimeError("GitHub's commit count is incomplete")
    year = user["contributionsCollection"]["contributionCalendar"]
    return dict(
        numbers=[
            (commits["total_count"], "commits"),
            (user["pullRequests"]["totalCount"], "pull requests"),
            (user["issues"]["totalCount"], "issues"),
            (sum(r["stargazerCount"] for r in user["repositories"]["nodes"]), "stars"),
            (user["repositoriesContributedTo"]["totalCount"], "projects joined"),
        ],
        year=year["totalContributions"],
        weeks=[sum(d["contributionCount"] for d in w["contributionDays"]) for w in year["weeks"]],
    )


def wakatime():
    key = base64.b64encode(os.environ["WAKATIME_API_KEY"].encode()).decode()
    for _ in range(4):
        stats = fetch("https://api.wakatime.com/api/v1/users/current/stats/last_30_days", {"Authorization": f"Basic {key}"})["data"]
        if stats.get("is_up_to_date", True):
            break
        time.sleep(8)   # WakaTime is still counting
    named = [(x["name"], x["total_seconds"], x["percent"]) for x in stats["languages"] if x["name"] != "Other"]
    if not named:
        raise RuntimeError("WakaTime sent no languages")
    pick = lambda name: stats.get(name + "_including_other_language") or stats[name]
    return dict(total=pick("total_seconds"), daily=pick("daily_average"), languages=named[:5])


# ---- drawing ----
class Card:
    def __init__(self, width, height, theme, label, corners):
        self.width, self.height, self.colours, self.label, self.corners = width, height, THEMES[theme], label, corners
        self.used, self.parts = {}, []

    def measure(self, text, size, font="text"):
        f = FONTS[font]
        return sum(f["glyphs"].get(c, f["glyphs"].get(" ", [300]))[0] for c in text) * size / f["em"]

    def text(self, x, y, text, size, colour, font="text", right=False):
        f, scale = FONTS[font], size / FONTS[font]["em"]
        if right:
            x -= self.measure(text, size, font)
        letters, at = [], 0
        for c in text:
            width, shape = f["glyphs"].get(c, (300, ""))
            if shape:
                name = self.used.setdefault((font, c), (f"g{len(self.used)}", shape))[0]
                letters.append(f'<use href="#{name}" x="{at}"/>')
            at += width
        self.parts.append(f'<g transform="translate({x:.1f} {y:.1f}) scale({scale:.5f} {-scale:.5f})" fill="{self.colours[colour]}">{"".join(letters)}</g>')

    def add(self, svg):
        self.parts.append(svg)

    def save(self, name):
        w, h, (left, right) = self.width, self.height, self.corners
        back = (f'<path fill="{self.colours["back"]}" d="M{left} 0H{w - right}a{right} {right} 0 0 1 {right} {right}V{h - right}a{right} {right} 0 0 1 -{right} {right}'
                f'H{left}a{left} {left} 0 0 1 -{left} -{left}V{left}a{left} {left} 0 0 1 {left} -{left}z"/>')
        shapes = "".join(f'<path id="{n}" d="{d}"/>' for n, d in self.used.values())
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / name).write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img"><title>{self.label}</title>'
                                f'<defs>{shapes}</defs>{back}{"".join(self.parts)}</svg>\n')


def short(n):
    return f"{n / 1000:.1f}k" if n >= 10000 else f"{n:,}"


def spell(seconds):
    hours, minutes = divmod(round(seconds / 60), 60)
    return " ".join(part for part in (f"{hours}h" if hours else "", f"{minutes}m" if minutes else "") if part) or "0m"


def share(percent):
    return f"{percent:.0f}%" if percent >= 1 else "under 1%"


def draw_github(data, theme):
    card = Card(640, 200, theme, "GitHub stats: " + ", ".join(f"{n:,} {what}" for n, what in data["numbers"]), (0, 14))
    x = 28
    widths = [max(card.measure(short(n), 27, "title"), card.measure(what, 13.5)) for n, what in data["numbers"]]
    gap = (640 - 56 - sum(widths)) / (len(widths) - 1)
    for (n, what), width in zip(data["numbers"], widths):
        card.text(x, 52, short(n), 27, "main", "title")
        card.text(x, 73, what, 13.5, "soft")
        x += width + gap
    weeks, step = data["weeks"], 584 / len(data["weeks"])
    # Square root, so one huge week does not flatten the rest
    top = max(weeks) ** .5 or 1
    for i, n in enumerate(weeks):
        tall = max(4, 62 * n ** .5 / top)
        card.add(f'<rect x="{28 + i * step:.1f}" y="{158 - tall:.1f}" width="{step - 3:.1f}" height="{tall:.1f}" rx="2.5" fill="{card.colours["main" if n else "faint"]}"/>')
    card.text(28, 182, f"{data['year']:,} contributions in the last year", 14, "ink")
    card.save(f"github-{theme}.svg")


PAW = ('<ellipse cx="0" cy="3" rx="4.6" ry="3.9"/><ellipse cx="-5.4" cy="-1.6" rx="1.9" ry="2.5" transform="rotate(-24 -5.4 -1.6)"/><ellipse cx="-2" cy="-4.6" rx="2" ry="2.7"/>'
       '<ellipse cx="2" cy="-4.6" rx="2" ry="2.7"/><ellipse cx="5.4" cy="-1.6" rx="1.9" ry="2.5" transform="rotate(24 5.4 -1.6)"/>')


def draw_wakatime(data, theme):
    rows = data["languages"]
    height = max(158, 56 + 34 * len(rows))
    card = Card(840, height, theme, f"Coding in the last 30 days: {spell(data['total'])}. " + ", ".join(f"{name} {share(percent)}" for name, _, percent in rows).replace("&", "&amp;"), (14, 14))
    card.add(f'<defs><g id="paw">{PAW}</g></defs>')
    middle = height / 2
    card.text(30, middle - 12, spell(data["total"]), 32, "main", "title")
    card.text(30, middle + 14, "in the last 30 days", 15, "ink")
    card.text(30, middle + 38, f"about {spell(data['daily'])} a day", 15, "soft")
    first = middle - 34 * (len(rows) - 1) / 2
    for i, (name, seconds, percent) in enumerate(rows):
        y = first + 34 * i
        card.text(262, y + 5.5, name, 16, "ink")
        for k in range(16):   # one paw for each 1/16 of the time, against the top language
            full = k < max(1, round(16 * seconds / rows[0][1]))
            card.add(f'<g transform="translate({392 + k * 18.5:.1f} {y:.1f}) rotate({12 if k % 2 else -12})" fill="{card.colours["main" if full else "faint"]}"><use href="#paw"/></g>')
        card.text(752, y + 5.5, spell(seconds), 15, "soft", right=True)
        card.text(812, y + 5.5, share(percent).replace("under 1", "0"), 16, "ink", right=True)
    card.save(f"coding-{theme}.svg")


if __name__ == "__main__":
    failed = False
    for read, draw in ((github, draw_github), (wakatime, draw_wakatime)):
        try:
            data = read()
            for theme in THEMES:
                draw(data, theme)
            print(f"{read.__name__}: updated")
        except Exception as error:
            failed = True
            print(f"::error::{read.__name__}: {type(error).__name__}: {error}")
    sys.exit(failed)
