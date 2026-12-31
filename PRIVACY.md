# Phosphor Show: Privacy

- **Telemetry:** none. No analytics, no crash reports, no account.
- **Network:** Show opens no connection to the internet. Two files can open one at all, and a test fails if a third does:
  - `bus.py`: Phosphor Link, a socket file on this computer that only your account can use. Off by default.
  - `ai/local.py`: a model on this computer, `127.0.0.1` only. It follows no redirect and uses no proxy. Off until you start the assistant.
- **Updates:** only when you click Help, Check for Updates. Then `dnf` asks the Phosphor repository.
- **The engine:** LibreOffice's update module isn't included, and links to pictures on the web in a deck aren't loaded.
- **The assistant:** the text of your deck goes to the model you chose, on this computer. If you link Phosphor Local AI and its model runs somewhere else, your text goes there; Show says so before you link it.
- **Safety copies:** your open deck is copied to `~/.local/state/phosphor-show/` while you work, readable only by you, and removed when you save or close. Decks with a password are never copied there.
- **Journal:** suggestions you applied or refused are listed in the same folder. Tools, Phosphor Link, What Was Changed shows it.
- **Proof:** `phosphor-show --selftest` passes with no network at all (`unshare -rn`). See [TESTING.md](TESTING.md).
