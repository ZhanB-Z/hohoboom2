# Ho-Ho-Boom!

**Save Christmas from the Snow Queen's army!**

**Play online: https://185-32-85-29.sslip.io**

![Main menu](screenshots/menu.webp)

A top-down New Year shooter: waves of monsters, power-ups and traps hidden in gifts,
upgrades between waves, a boss every 5 waves, and four modes — 15, 20, 25 or 35 waves — ending with the Snow Queen, and a shared leaderboard.
Nothing to install: the game runs in the browser from `index.html`; the code is in `js/`.

The in-game text is in Russian for now; an English version is planned.

## Screenshots

| | |
|---|---|
| ![Ice Laser](screenshots/battle_laser_fan.webp) | ![Garland](screenshots/battle_garland.webp) |
| ![The final wave](screenshots/battle_final.webp) | ![Krampus arrives](screenshots/battle_krampus.webp) |
| ![The Nutcracker and a crowd](screenshots/battle_nutcracker.webp) | ![The Snow Queen's rage](screenshots/battle_queen.webp) |

## How to play
Open https://185-32-85-29.sslip.io in a browser, or download the repository and open `index.html`.
How the game is hosted: [docs/server.md](docs/server.md).

## Game stats
The online version records anonymous game events: which upgrades were offered and picked, what hit Santa, on which wave a run ended, and how long each weapon was used. The events contain no names or IP addresses; the player is a random ID kept in the browser. The game opened as a file sends nothing.

## Controls
- WASD / arrow keys — move
- Mouse — aim
- Left click / Space — shoot
- Shift — dash
- Q / mouse wheel / 1–4 — switch weapon
- Tab — skills
- P — pause and volume
- R — restart (press twice during a run)
- M — mute
- L — leaderboard
- N — change your name (in the leaderboard)

## Version
0.48.0. See [CHANGELOG.md](CHANGELOG.md) for the full history.
