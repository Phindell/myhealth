# Install with Claude on your Raspberry Pi

Open Claude Code on the Pi and paste this whole message:

---

Please install my MyHealth app on this Raspberry Pi.

0. Check there is at least 400 MB free with `df -h ~`. If not, tell me what is using the space before deleting anything.
1. If `~/myhealth` already exists, `cd` into it and run `./update.sh`, then skip to step 4.
2. Otherwise run: `git clone https://github.com/Phindell/myhealth.git ~/myhealth`
3. Run `cd ~/myhealth && ./install.sh`. It asks for my sudo password to install the background services. If it fails, read the error, fix it and run it again (it is safe to re-run).
4. Run `./myhealth status` and `curl -s http://127.0.0.1:$(grep MYHEALTH_PORT .env | cut -d= -f2)/health` to check it is running.
5. Run `./myhealth url` and tell me the web address to open on my iPhone.

Don't change my existing Mi scale → Garmin script. This app only reads from Garmin Connect.

---

Then on your iPhone/iPad:

1. Open the address in **Safari** (on the same Wi-Fi as the Pi).
2. Tap **Share → Add to Home Screen**.
3. Tap **Protect your data with a PIN** and choose a 4–8 digit PIN.
4. Tap **Connect your Garmin account**. Use the same account your scale uploads to. If Garmin sends you a code, enter it on the next screen.

## Later

Ask Claude on the Pi things like:

- "Update my MyHealth app": runs `~/myhealth/update.sh`
- "Is my MyHealth app running?": runs `~/myhealth/myhealth status`
- "Show the MyHealth app logs": runs `~/myhealth/myhealth logs`
- "I forgot my MyHealth app PIN": runs `~/myhealth/myhealth reset-pin`
