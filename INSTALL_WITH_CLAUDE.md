# Install with Claude on your Raspberry Pi

Open Claude Code on the Pi and paste this whole message:

---

Please install my GLP-1 Tracker app on this Raspberry Pi.

0. Check there is at least 400 MB free with `df -h ~`. If not, tell me what is using the space before deleting anything.
1. If `~/glp1-tracker` already exists, `cd` into it and run `./update.sh`, then skip to step 4.
2. Otherwise run: `git clone https://github.com/Phindell/glp1-tracker.git ~/glp1-tracker`
3. Run `cd ~/glp1-tracker && ./install.sh`. It asks for my sudo password to install the background services. If it fails, read the error, fix it and run it again (it is safe to re-run).
4. Run `./glp1 status` and `curl -s http://127.0.0.1:$(grep GLP1_PORT .env | cut -d= -f2)/health` to check it is running.
5. Run `./glp1 url` and tell me the web address to open on my iPhone.

Don't change my existing Mi scale → Garmin script. This app only reads from Garmin Connect.

---

Then on your iPhone/iPad:

1. Open the address in **Safari** (on the same Wi-Fi as the Pi).
2. Tap **Share → Add to Home Screen**.
3. Tap **Protect your data with a PIN** and choose a 4–8 digit PIN.
4. Tap **Connect your Garmin account**. Use the same account your scale uploads to. If Garmin sends you a code, enter it on the next screen.

## Later

Ask Claude on the Pi things like:

- "Update my GLP-1 tracker": runs `~/glp1-tracker/update.sh`
- "Is my GLP-1 tracker running?": runs `~/glp1-tracker/glp1 status`
- "Show the GLP-1 tracker logs": runs `~/glp1-tracker/glp1 logs`
- "I forgot my GLP-1 tracker PIN": runs `~/glp1-tracker/glp1 reset-pin`
