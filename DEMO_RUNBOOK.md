# Final presentation runbook

## Start and stop

1. Open a terminal in the repository root. Keep the saved `.env` containing AIRouter and Sarvam credentials.
2. Run `.venv\Scripts\python.exe -m scripts.serve --presentation`.
3. Open http://127.0.0.1:8000 in Edge/Chrome. Allow the microphone. Use **Ctrl+Shift+R** after a code update.
4. Check **Full duplex · experimental**, an unmuted microphone and **TTS / sarvam**. An explicit push-to-talk selection is remembered; select full duplex before starting if needed.
5. Choose an eligible retailer. Use an explicit English/Hindi override for a rehearsed opening, or automatic mode to demonstrate the saved retailer language.

The preset keeps `runtime/presentation.sqlite3`; it creates a separate database on first use. Existing stock reservations, contact limits and orders persist across refresh/restart. `--presentation --temporary` creates an independent clean fixture without modifying the saved presentation database. Export a receipt/call review before stopping a temporary instance.

End the call and use **Ctrl+C** in the server terminal to close the demo. A second server on the same port should not be started.

## Suggested five-minute demonstration

Use an eligible **Mahalaxmi Mart / R063** in a fresh fixture, or another eligible retailer after checking its availability.

1. Confirm identity and permission naturally. Ask to switch Hindi/English, then ask for distributor stock or a product comparison. Notice that shop shelf stock remains unknown.
2. Request **10 Parachute Coconut Oil 500 ml bottles and 5 Saffola Gold 1 litre packs**. Say “and that's all / और बस” after a short pause. The call should continue; it should not place the order or treat list completion as hang-up.
3. Correct Parachute to **15 bottles**. On an unchanged fresh source catalogue, the full current review totals **₹3,480**. Use the actual displayed prices and availability if a different fixture is used.
4. Say “Yes, but only if delivery tomorrow is guaranteed.” Expect no capture and no invented delivery promise. A simulated request/ticket is not a guarantee.
5. Ask for the complete current review. Inspect every line and approve that exact displayed review in a new voice turn. Approval may interrupt its audio. Verify **one** captured reservation, its reference, quantities, total and inventory evidence.
6. Ask for the order reference again. Show that receipt questions remain possible, the order stays immutable and no second reservation is created. Open Records and the receipt, then export call review.

If a pack is omitted, expect a clarification: “Parachute Coconut Oil, 10 packs” does not specify 200 ml / 500 ml / 1 litre. No carton/box conversion should be invented.

## Optional stand-out demonstrations

- Interrupt a long reply with a genuine correction. Playback should stop while the microphone stays available. A partial STT caption alone must not execute a write.
- Show a ticket or attributed competitor observation continuing alongside the order, without fabricating a human transfer or verified market finding.
- Show a separately confirmed brief-response preference on a later eligible call. Current language switches do not silently change saved preferences.
- Choose **Inbound assistance · read only** for own history/prices. Demonstrate that requests to write an order or inspect another retailer are blocked.
- Open overflow → System information / Diagnostics / Demo scenarios. Explain synthetic data, CPU policy, illustrative economics and the one-call prototype boundary.

## Recovery during the presentation

| Symptom | Action |
|---|---|
| Assistant cannot be interrupted | Check the header says **Full duplex** and microphone says **Listening**. Push-to-talk requires holding the mic button; it is not continuously listening. |
| Real-room echo or unreliable automatic interruption | End the call, choose **Push-to-talk**, start an eligible call, and hold the microphone button to interrupt/reply. Headphones can improve speaker/microphone separation. |
| Audio blocked by browser | Use Replay reply and check player/device volume. |
| Microphone unavailable or muted | Allow browser permission, unmute, or use Retry microphone. Keep the tab visible; hiding it deliberately mutes an active hands-free microphone. |
| Provider quota/balance/timeout | Use the explicit error and existing draft/receipt; avoid repeated blind retries. Never rerun a successful transaction merely because speech failed. End remains available. |
| Retailer unavailable after a prior call | Select another eligible retailer. Refreshing does not bypass attempt limits. For an independent demonstration, stop and use a separate temporary fixture. |

## What to say accurately

The model controls conversation and proposes tools; backend code owns commercial authority. Captured orders are reservations, not delivery. Account selection and tickets are simulated. Language support is a candidate pipeline, not universal native-speaker certification. Offline tests and a synthetic mic do not establish live acoustic quality. Selective verification and same-model checks retain residual risk.

No paid benchmark or provider warm-up is required. Starting the server does not make a paid probe; calls use provider credits. Keep only one demo process running, and avoid benchmarks during the presentation.

Earlier runbooks are preserved in [history](docs/history/DEMO_RUNBOOK_PRE_FINAL.md). The final source archive is `runtime/submission/marico_source.zip`; its external hash is recorded in `results/stage9_package.json`. Inside the ZIP, `MANIFEST.json` records per-file integrity.
