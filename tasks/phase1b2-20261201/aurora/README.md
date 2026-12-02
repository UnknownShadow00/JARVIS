# JARVIS desktop

Use the authenticated loopback service described in [the operator guide](../../docs/local-application.md).
Start the enrolled backend first and provide the same JARVIS_API_TOKEN to the
desktop process. JARVIS_DESKTOP_PORT selects its port (default 8000).
The host is fixed at 127.0.0.1. Use a desktop environment with Chromium
renderer sandbox support.

```bash
npm ci
npm test
npm audit --audit-level=high
npm start
```

Send streams a persisted turn. Stop disconnects only its socket. Restore
latest turn retrieves the latest saved answer or interruption state.
Reconnection restores history without submitting the message again.
The desktop profile stores a random session identifier for each port.
The service uses one bearer identity. Anyone with access to that identity
and session identifier can request its history.

The Electron main process owns the HTTP and WebSocket clients. The renderer
can send a message, stop its turn, restore history and receive display events.
Microphone, camera, screen capture, navigation, popups and downloads are
disabled. Text chat does not require an audio device.

The Node contract tests use Electron and DOM doubles. The desktop transport
and the actual GUI have separate integration commands in the operator guide.

After a cancelled turn, Restore latest turn shows the prior committed answer
and the interruption status separately. The native desktop does not request
audio permissions. A backend voice pipeline can share this conversation when
an operator explicitly selects this profile's session ID in the backend's
private configuration. See the linked operator guide for the fixture and live
audio procedure.

For the Windows x64 portable ZIP, user-local setup, verified Nexus SSH forward
and native GUI preflight, see [the Windows desktop instructions](windows/README.md).
