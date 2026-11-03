# 🤝 Contributing

Thanks for wanting to help!

## Reporting a bug

Open an issue with:
- what you were doing,
- what happened and what you expected,
- your launcher (vanilla, Lunar, Badlion, TLauncher…) and Windows version,
- if possible, the relevant lines from `chat_capture.txt` (without private messages).

## Contributing code

1. Fork the repo and create a branch: `git checkout -b my-feature`
2. Keep the program in **a single file** (`mineberry_overlay.py`) as long as it's reasonable: it keeps installation simple.
3. Run the tests: `pip install pytest` then `python -m pytest tests` (they also run automatically on every push).
4. Check that it runs: `python mineberry_overlay.py --log tests/sample.log --replay`
5. Open a pull request explaining what it changes.

## Golden rule

The overlay **reads** the log and nothing else. No game injection, no automatic commands or messages: we don't want anyone getting banned.
