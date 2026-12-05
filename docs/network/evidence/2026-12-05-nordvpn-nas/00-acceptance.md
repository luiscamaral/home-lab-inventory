# NordVPN for the NAS: request and acceptance

Recorded UTC: 2026-12-05T02:44:51Z

## Request

The user asked for a NordVPN client on pfSense for Download Station traffic from `192.168.2.50`.

User's exact words, 2026-12-05:

> I have nordvpn subscription, is it something we can setup on pfsense?

> Please, proceed implementing this persisted on this project. For access token, interact with the user to
> request for it to be saved on macos `security` safe.

## Resources and cost

| Resource | Provider | Account | Cost | Delete |
| --- | --- | --- | --- | --- |
| NordVPN access token | NordVPN (Nord Account) | the user's existing NordVPN subscription | none, the subscription is already paid | Nord Account, NordVPN, Access token, Revoke |
| macOS Keychain item `nordvpn-access-token` | local Keychain | `lamaral` | none | `security delete-generic-password -s nordvpn-access-token -a "$USER"` |
| pfSense package `pfSense-pkg-WireGuard` | Netgate package repo | pfSense | none | System, Package Manager, remove |

Billing check: no new plan, trial or paid add-on. Port forwarding is not sold by NordVPN, so no paid add-on applies.
The user creates the token. The agent does not log in to the Nord account.
