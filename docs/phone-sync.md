# Syncing the phone with the PC

## Set up once

1. **Install the phone app:** download the APK from the [releases page](https://github.com/migl06/foliowarden/releases) or [build it yourself](development.md#building-the-android-app), copy it to the phone and tap it there.
2. **Pair:**
   - PC: **Sync → Pair device**. A QR code appears.
   - Phone: **More → Sync → Scan QR code**.
   - PC: click **Pair** (within 90 seconds).

## Moving from the app with the old ID

For Android the phone app is now `io.github.migl06.foliowarden` (before: `com.depotlive.app`). Android takes it for another
app: the new one is installed **beside** the old one, is empty and has to be paired again. The depot data comes from the PC.

1. **First, in the old app:** **More → Sync → Save backup**. If you synced with the broker or read a PDF on the phone itself,
   do that on the PC too. Do not uninstall the old app yet.
2. Install the new app and pair it as above.
3. If something is missing that was only on the phone: **Load backup** in the new app. This replaces depot and transactions
   with the state of the old phone app, and **Sync now** later takes the state of the PC again.
4. **Set up again**, because this is neither on the PC nor in the backup: broker plugins, widget, password and fingerprint of
   the app, language, "Sync automatically" (if you had it off), view settings such as the search history, the permission for
   notifications and the exemption from battery restrictions.
5. All fine: uninstall the old app (otherwise both report), on the PC under **Sync** choose **Remove** for the old device and
   delete the backup file, it is not encrypted. Before Android 10 it lies in the storage of the old app: copy it out before
   uninstalling if you still need it.

## Afterwards

The phone syncs by itself while FolioWarden runs on the PC: when the app is opened, when you return to it (at most every
5 minutes) and in the background about every 15 minutes (Android decides the exact moment). No code, no PIN, no IP address.
**More → Sync** shows "As of …"; **Sync now** still works by hand.

- **Sync automatically** (phone, on by default): switch off to sync by hand only.
- **Keep running in the background** (PC under Sync, off by default): FolioWarden no longer ends with the last tab while a
  phone is paired. After restarting the PC, FolioWarden has to be started again.
- Data is only transferred when something changed on the PC (broker sync, transactions, watchlists, alarms, notifications,
  simulation round). The phone fetches prices itself.
- Banners of the day go both ways with every sync. Each device remembers on its own what it has shown.
- If you synced with the broker or read a PDF on the phone itself and the PC is older or does not know one of those
  transactions, the phone keeps its depot. **Sync now** then takes the state of the PC.

## Good to know

- **Security:** the transfer is end-to-end encrypted. Only paired phones get data.
- **No port forwarding** in router or firewall needed.
- **Internet:** a public iroh server (relay) helps to connect. It cannot read anything, but sees that and when your devices
  connect. In the same Wi-Fi the data normally goes directly, on the road also through the relay.
- **Phone lost or sold:** on the PC under **Sync**, choose **Remove** for the device.
- **Do not pass on the QR code** or let it be photographed while it is valid (10 minutes).

## If it does not work

| Problem | Solution |
| --- | --- |
| "PC not reachable" | Is FolioWarden running on the PC? Do both have internet? Try switching off a VPN. |
| The state stays old | Switch on "Keep running in the background" on the PC. Lift the battery restriction for FolioWarden on the phone. |
| "This phone is not paired" | **Pair again** on the phone. |
| "The data on this phone cannot be opened" | Restart the phone. If that does not help: **Start over**, then pair again. |
| Password of the phone app forgotten | **Forgot your password?** deletes all data of the app on the phone. Then pair again. |
| "This is not a pairing code" | Choose **Pair device** on the PC and scan that code. |

## Protecting the data

On the phone the app's data is encrypted, with its key protected by the Android Keystore. On the PC new data folders are
encrypted, existing ones only after `./foliowarden.sh encrypt`. More: [data.md](data.md#encryption).

A password for the phone app is optional ("Settings → Security"). It applies to the phone only and is not synced.
