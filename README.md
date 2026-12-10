# GLP-1 Tracker

A small, private web app for the Raspberry Pi. It keeps your GLP-1 progress together in one place:

- **Weight & body composition** from your Mi scale, read back from Garmin Connect (your existing scale → Garmin script is untouched)
- **Doses & injections**: medication, mg, site rotation and a next-dose countdown
- **Side effects**: tap symptoms and rate them 1–5
- **Blood pressure**: readings, 7- and 30-day averages, category colours, and a trend chart
- **Blood tests**: enter a whole panel at once, see the change against your last result, out-of-range flags and history charts
- **Garmin stats**: steps, sleep and resting heart rate
- **Doctor summary**: a printable page, a one-tap Share PDF (with the weight chart) and CSV export

Charts mark every dose change, so you can see how each step-up affects weight, BP, labs and side effects.

Everything is stored in `data/glp1.db` on the Pi and never leaves your home network. The only outside connection is to Garmin Connect.

## Install

See **[INSTALL_WITH_CLAUDE.md](INSTALL_WITH_CLAUDE.md)**. You paste one message into Claude on the Pi.

To install by hand instead:

```bash
git clone https://github.com/Phindell/glp1-tracker.git ~/glp1-tracker
cd ~/glp1-tracker && ./install.sh
```

## Day to day

| Command (in `~/glp1-tracker`) | What it does |
|---|---|
| `./glp1 url` | Show the address for your iPhone/iPad |
| `./glp1 status` | Is it running, and when is the next sync |
| `./glp1 sync` | Sync from Garmin now (`./glp1 sync 365` re-checks a year) |
| `./glp1 logs` | Recent log lines |
| `./glp1 update` | Back up, pull the latest version, re-install |
| `./glp1 backup` | Back up the database now (also runs nightly; keeps 30) |
| `./glp1 reset-pin` | Remove a forgotten PIN (then set a new one in Settings) |
| `./glp1 login` | Garmin login from the terminal (the web page does the same) |
| `./glp1 uninstall` | Remove the services (keeps your data) |

## Notes

- Space: about 150 MB installed. Your data grows by roughly 0.5 MB a year, plus up to 30 nightly backups. It uses about 60 MB of memory.
- **Share PDF:** on plain `http://` the iPhone opens the PDF and you share it from there. Over `https://` (for example Tailscale's HTTPS) it goes straight to the share sheet.

- Garmin login: your password is sent to Garmin once and isn't stored. Login tokens are saved in `~/.garminconnect` (readable only by you).
- Sync runs every 2 hours. The first sync pulls 2 years of weigh-ins and 30 days of activity.
- If the Mi scale misses a weigh-in, add it on the **Trends** page.
- Lab reference ranges are typical values. Change them in **Settings** to match your own lab's report. UK/EU and US unit presets are included.
- **PIN lock:** turn it on in Settings, or from the prompt on the Home page. Each device asks for the PIN once, then remembers it for 90 days. Changing the PIN signs out every device. After 5 wrong tries it locks for 5 minutes. Don't expose the port to the internet: it's plain HTTP for your home network. For access away from home, use Tailscale.
- This is a personal record-keeping tool, not medical advice.
