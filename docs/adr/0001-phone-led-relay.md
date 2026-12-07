# Phone relay for BJ_LED_M strips

Status: Accepted

## Context

The tested BJ_LED_M accepts the RGB protocol used by MohuanLED. Native Windows
GATT connections stalled during testing, while Android Chrome successfully
connected and wrote colors. Web Bluetooth requires a secure browser context.
Asking each phone user to install a local certificate would complicate setup.

## Decision

Serve the interface as static HTTPS files on GitHub Pages. Chrome on Android
connects directly to the PC's HTTP LAN service using Local Network Access
permission and fetch streaming. The PC continues accepting only its configured
subnet. No public tunnel or hosted room-data service is used.

A single-use, two-minute handoff preserves the phone identity. Its code is put
in the URL fragment and removed from browser history when the interface starts.
The browser uses a device-scoped bearer in persistent local storage so closing
a tab does not create another identity. Same-origin cookies remain a fallback. CORS accepts only
the configured interface origin. Each strip belongs to one phone identity and
has a renewable tab lease; another device cannot control that lease. Strip
signals are separate from the phone's visuals and vibration.

## Consequences

The interface needs internet to load. Live signals remain on the LAN, and
normal use requires neither USB nor certificate installation. Local HTTP
traffic relies on the user's trusted LAN. Current Chrome on Android is the
supported phone browser; other browsers may lack Web Bluetooth or the required
local-network mixed-content exemption. Compatibility covers the captured
BJ_LED_M EEA0/EE01 RGB protocol, not arbitrary Bluetooth lighting products.

Static publishing includes only the six interface assets and `.nojekyll`.
Settings, identities, server files, audio and private keys are excluded.
