#!/usr/bin/env python3
"""Сводная статистика по профилю и публичным организациям GitHub → SVG-карточки.

Скрипт забирает публичные репозитории пользователя и все его публичные
организации и считает общие показатели: репозитории, звёзды, форки, языки.
Результат — SVG-карточка в каталоге assets/, которая встраивается
в профильный README.

Запуск:
    python scripts/github_stats.py
    STATS_USER=Rom1987 GITHUB_TOKEN=... python scripts/github_stats.py

Без токена используется публичный API GitHub (лимит 60 запросов в час).
С токеном лимит выше, а данные те же — только публичные репозитории.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

USER = os.environ.get("STATS_USER", "Rom1987")
API = "https://api.github.com"

HEADERS = {
    "Accept": "application/vnd.github+json",
    "User-Agent": f"{USER}-profile-stats",
}
if os.environ.get("GITHUB_TOKEN"):
    HEADERS["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"

W, H = 460, 190


def plural(n: int, one: str, few: str, many: str) -> str:
    n10, n100 = n % 10, n % 100
    if n10 == 1 and n100 != 11:
        return one
    if 2 <= n10 <= 4 and not 12 <= n100 <= 14:
        return few
    return many


def api_get(url: str):
    request = urllib.request.Request(url, headers=HEADERS)
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.load(response), response.headers.get("Link", "")
        except urllib.error.HTTPError as exc:
            if exc.code in (500, 502, 503, 504) and attempt < 2:
                continue
            detail = exc.read().decode("utf-8", "replace")[:300]
            raise RuntimeError(f"GitHub API {exc.code} для {url}\n{detail}") from exc
    raise RuntimeError(f"Не удалось получить {url}")


def get_all(url: str) -> list[dict]:
    items: list[dict] = []
    page = 1
    while True:
        separator = "&" if "?" in url else "?"
        data, link = api_get(f"{url}{separator}per_page=100&page={page}")
        items.extend(data)
        page += 1
        if 'rel="next"' not in link:
            break
    return items


def collect_stats() -> dict:
    organizations = get_all(f"{API}/users/{USER}/orgs")
    repos: dict[str, dict] = {}

    # Личные публичные репозитории (сам профильный репозиторий README не считаем).
    personal = [
        repo
        for repo in get_all(f"{API}/users/{USER}/repos?type=owner")
        if repo["name"] != USER
    ]
    for repo in personal:
        repos[repo["full_name"]] = repo

    for org in organizations:
        for repo in get_all(f"{API}/orgs/{org['login']}/repos?type=public"):
            repos[repo["full_name"]] = repo

    repo_list = list(repos.values())
    languages = Counter(repo["language"] for repo in repo_list if repo.get("language"))

    years = []
    for repo in repo_list:
        for field in ("created_at", "pushed_at"):
            value = repo.get(field)
            if value:
                years.append(datetime.fromisoformat(value.replace("Z", "+00:00")).year)

    return {
        "orgs": len(organizations),
        "repos": len(repo_list),
        "stars": sum(repo.get("stargazers_count", 0) for repo in repo_list),
        "forks": sum(repo.get("forks_count", 0) for repo in repo_list),
        "languages": languages,
        "first_year": min(years) if years else datetime.now().year,
        "last_year": max(years) if years else datetime.now().year,
    }


def svg_open(title: str, hint: str, description: str) -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-labelledby="title desc">
  <title id="title">{escape(title)}</title>
  <desc id="desc">{escape(description)}</desc>
  <style>
    text {{ font-family: 'Segoe UI', Ubuntu, 'Helvetica Neue', Arial, sans-serif; }}
    .title {{ font-size: 16px; font-weight: 600; fill: #58a6ff; }}
    .hint {{ font-size: 10px; fill: #8b949e; }}
    .num {{ font-size: 26px; font-weight: 700; fill: #e6edf3; }}
    .num-small {{ font-size: 19px; font-weight: 700; fill: #e6edf3; }}
    .label {{ font-size: 11px; fill: #8b949e; }}
    .lang {{ font-size: 11px; font-weight: 500; fill: #c9d1d9; }}
    .value {{ font-size: 11px; font-weight: 600; fill: #8b949e; }}
  </style>
  <rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="10" fill="#0f2027" stroke="#2c5364"/>
  <text class="title" x="24" y="33">{escape(title)}</text>
  <text class="hint" x="{W - 24}" y="33" text-anchor="end">{escape(hint)}</text>
  <line x1="24" y1="46" x2="{W - 24}" y2="46" stroke="#1f3b4d" stroke-width="1"/>
"""


def metric(center_x: int, number_y: int, value: str, label: str, small: bool = False) -> str:
    css = "num-small" if small else "num"
    return (
        f'  <text class="{css}" x="{center_x}" y="{number_y}" text-anchor="middle">{escape(value)}</text>\n'
        f'  <text class="label" x="{center_x}" y="{number_y + 16}" text-anchor="middle">{escape(label)}</text>\n'
    )


def render_stats(stats: dict) -> str:
    period = f"{stats['first_year']}–{stats['last_year']}"
    rows = [
        (str(stats["repos"]), plural(stats["repos"], "репозиторий", "репозитория", "репозиториев"), False),
        (str(stats["orgs"]), plural(stats["orgs"], "организация", "организации", "организаций"), False),
        (str(len(stats["languages"])), plural(len(stats["languages"]), "язык", "языка", "языков"), False),
        (period, "период активности", True),
    ]
    columns = [126, 334]
    body = []
    for index, (value, label, small) in enumerate(rows):
        column = columns[index % 2]
        number_y = 96 if index < 2 else 152
        body.append(metric(column, number_y, value, label, small=small))

    divider = f'  <line x1="{W // 2}" y1="62" x2="{W // 2}" y2="170" stroke="#1f3b4d" stroke-width="1"/>\n'
    return (
        svg_open(
            "GitHub в цифрах",
            "профиль + организации",
            "Сводная статистика по публичным репозиториям пользователя и его организаций",
        )
        + divider
        + "".join(body)
        + "</svg>\n"
    )


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    stats = collect_stats()
    ASSETS.mkdir(parents=True, exist_ok=True)
    (ASSETS / "github-stats.svg").write_text(render_stats(stats), encoding="utf-8", newline="\n")

    print(f"Пользователь: {USER}")
    print(f"Организаций: {stats['orgs']}")
    print(f"Публичных репозиториев: {stats['repos']}")
    print(f"Звёзд: {stats['stars']}, форков: {stats['forks']}")
    print("Языки: " + ", ".join(f"{name} {count}" for name, count in stats["languages"].most_common()))
    print(f"Карточка обновлена: {ASSETS / 'github-stats.svg'}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (urllib.error.URLError, RuntimeError) as error:
        print(f"Ошибка: {error}", file=sys.stderr)
        raise SystemExit(1)
