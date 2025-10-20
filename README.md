# 🕰️ Watchkeep

**A quiet hourglass for modern work.**

Watchkeep is a dead-simple desktop overlay that keeps you anchored in your current time block.  
No calendars, no dashboards, no noise — just a faithful little window that counts your hours like the turning of an old glass.

## ✨ Why Watchkeep?

Most time apps demand your attention.  
**Watchkeep** just keeps watch.

- 🧭 Reads a plain-text weekly schedule (`.txt`)
- 🪶 Frameless mini overlay — always on top, always calm
- ⏳ Automatic countdown like an hourglass
- 🔁 Switches time blocks automatically
- 💾 Remembers position and settings
- ⚙️ Built with pure Python + `tkinter` — no dependencies, no bloat

No accounts. No telemetry.  
Just you and your time.

## 📄 Example Config

```text
Sun, Sat:
  Mode: No Work

Mon:
  7:00AM - 8:00AM | Mode: Deep Work | Label: Design
  8:00AM - 8:30AM | Mode: Break
  8:30AM - 10:00AM | Mode: Client Work | Label: Project A
````

The format is human-readable and version-friendly.
Write your week once — Watchkeep handles the rest.

## 💻 Run It

```bash
python timeblock_overlay.py
```

* Watchkeep reads your config
* Detects your current time block
* Shows a floating countdown overlay
* Switches blocks automatically through the day

Toggle between **Full Mode** (menu + controls) and **Mini Mode** (frameless overlay) anytime.

## 🧾 License

This project is licensed under the **Mozilla Public License 2.0** (MPL-2.0).

You are free to use, modify, and distribute Watchkeep — even commercially —
provided that any modified source files remain under the same license and attribution is kept.

See [LICENSE](./LICENSE) for details.

## 💡 Contributing

Watchkeep is built on one quiet conviction:

> *Focus is a form of faithfulness.*

If you extend it, improve it, or profit from it —
keep the simplicity intact, and give back what you touch.

Pull requests and forks are welcome.
Let your version of Watchkeep keep others on watch too.

## 🪶 Author’s Note

Watchkeep isn’t trying to make you more efficient.
It’s here to remind you to be **present** — one block, one hour, one watch at a time.

> *“Blessed is that servant whom his master will find keeping watch.”*
> — Matthew 24:46
