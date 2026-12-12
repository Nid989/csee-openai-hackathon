# Pet (T0009)

A cat sits beside the MacBook notch holding a marble. It offers to take over a routine, uses the marble as its cursor, and asks before sending.

```bash
cd app
npm install
npm start            # overlay over the real notch (tray icon: watch on/off, pet, restart, quit)
npm run stage        # mock desktop with every state, for demos without a notch
npm run fake-brain   # scripted brain on ws://127.0.0.1:8787/pet (add -- --fast); otherwise the app runs the same script built in
npm test             # engine + fake brain tests
npm run shoot        # screenshots of every state into shots/
```

Keys: Cmd+Shift+. toggles watching, Esc stops a run. Pets: Felix (default), Pip or Clippy (`--pet=pip`, `--pet=clippy` or tray).
Brain contract: `src/shared/protocol.ts`.
