# Stock news bot on GitHub (free, no card)

GitHub runs `newsbot.py --once` every 5 minutes (`.github/workflows/news.yml`).
New headlines go to the Telegram channel; posted ones are remembered in `seen.json`,
which the workflow commits back to the repository.

## One-time setup
1. The repository must be **public** so scheduled runs are free and unlimited.
2. Repository → Settings → Secrets and variables → Actions → New repository secret:
   name `TELEGRAM_BOT_TOKEN`, value = the token from @BotFather. It stays hidden.
3. Edit `config.json`: set `channel` (e.g. `@mychannel`) and the feeds you want.
4. Actions tab → "Post stock news" → Run workflow, to start it right away.
   The first run only records today's headlines; new ones post from the next run.

## Notes
- GitHub can start scheduled runs a few minutes late at busy times.
- `keywords` in config.json (optional) limits posts to headlines containing those words.
- Run locally instead: `TELEGRAM_BOT_TOKEN=... python3 newsbot.py` (loops every 60 s);
  `newsbot.service` is a systemd unit for running it on a Linux server.

## Self-check before posting (verify.py)
Every headline is checked first; anything that fails is held back and logged
as `HELD:` with the reason in the Actions log.
1. Fresh: published in the last 6 hours.
2. Real source: the link goes to that source's own website.
3. Numbers match: a big claim ("crashes", "soars", "record low") about Bitcoin,
   an index or an S&P 500 company must match live prices, or it is held.
4. Telegram channels: a post needs a matching mainstream headline, or a price
   move the check confirms.

Test any headline without posting: Actions → "Check a headline (never posts)".
