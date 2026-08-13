# Incident 001 — NetWatch Dashboard Blocked over WireGuard

## Project Type

Network troubleshooting, Linux firewall administration, WireGuard remote access, and application observability.

## Mission Objective

Restore private remote access to the NetWatch dashboard without broadly exposing TCP port `8088` on other interfaces.

## Environment

- Linux server
- NetWatch running as an enabled user `systemd` service
- HTTP dashboard bound intentionally to `0.0.0.0:8088`
- WireGuard remote-access tunnel on `wg0`
- UFW host firewall
- Application access log with client, method, sanitized path, and status

Private peer identities, public endpoints, and WireGuard keys are intentionally omitted.

## Expected Behavior

A connected WireGuard client should be able to open the NetWatch dashboard through the server's VPN address and receive live status data from `/api/status`.

## Actual Behavior

The dashboard worked from the server but timed out from a phone connected through WireGuard.

This created several plausible failure domains:

1. NetWatch process or HTTP listener
2. WireGuard handshake or client route
3. Host firewall policy
4. Application-level request handling
5. Browser cache or HTTP/HTTPS behavior

## Investigation

### 1. Proved application health locally

The service was active, listened on every intended host interface, and returned HTTP `200` locally:

```text
systemd service: active
listener: 0.0.0.0:8088
GET /: 200
GET /api/status: 200
```

This showed that NetWatch itself was available before changing network policy.

### 2. Proved the VPN tunnel was alive

WireGuard showed recent peer handshakes and increasing transfer counters. The client profile routed the VPN subnet correctly.

A fresh handshake alone was not treated as proof that the application path worked. It only proved that authenticated tunnel traffic could reach the WireGuard endpoint.

### 3. Used negative application evidence

No remote-client request appeared in NetWatch's access log during the failed attempt.

That placed the failure before application request handling:

```text
client route → WireGuard → host network/firewall → NetWatch socket
                                      ^ suspect boundary
```

### 4. Correlated the attempt with kernel firewall logs

The kernel recorded blocked TCP SYN packets with this safe, reduced evidence:

```text
[UFW BLOCK] IN=wg0 SRC=<vpn-client> DST=<server-vpn-ip> PROTO=TCP DPT=8088 SYN
```

This proved the request crossed the WireGuard tunnel and reached the server, but UFW dropped it on the host INPUT path before the listening socket received it.

## Root Cause

UFW had no INPUT allowance permitting WireGuard clients on `wg0` to reach NetWatch on TCP port `8088`.

The application binding and firewall policy were separate controls:

- `0.0.0.0:8088` made NetWatch willing to accept traffic arriving on host interfaces.
- UFW still decided whether that traffic could reach the socket.

## Resolution

A narrow UFW rule was applied with this policy shape:

```text
incoming interface: wg0
source: WireGuard client subnet only
destination: server VPN address only
protocol: TCP
destination port: 8088
```

A broad rule such as `ufw allow 8088/tcp` was deliberately avoided because it could permit the service on interfaces outside the private VPN path.

## Validation

The same remote workflow was repeated after the rule change.

Server-side evidence showed:

```text
client=<vpn-client> method=GET path=/api/status status=200
```

No matching UFW block appeared. The operator then confirmed that the dashboard table rendered on the phone.

This validated the complete path:

```text
Phone browser
→ WireGuard client route
→ encrypted tunnel
→ server wg0 interface
→ UFW INPUT allowance
→ NetWatch TCP listener
→ /api/status HTTP 200
→ dashboard table rendered
```

## Before / After

**Before**

- NetWatch healthy locally
- WireGuard handshaking and transferring traffic
- Remote dashboard timed out
- UFW blocked TCP SYN packets on `wg0` to port `8088`
- No request reached the application log

**After**

- Firewall access limited to the WireGuard path
- Remote API request reached NetWatch and returned HTTP `200`
- Dashboard table rendered successfully on the phone
- No broad public/LAN firewall allowance was introduced

## What This Demonstrates

- Layered diagnosis across application, socket, route, VPN, and firewall boundaries
- Correct distinction between WireGuard handshake health and service reachability
- Use of both positive and negative evidence to narrow a fault domain
- Interpretation of TCP SYN and Linux INPUT firewall logs
- Least-privilege firewall design
- Functional validation from the real client, not just server-side status checks
- Safe documentation that preserves proof without exposing credentials or peer identities

## Professional Relevance

This incident demonstrates a repeatable network-support method:

1. Verify the service before changing policy.
2. Prove each network layer independently.
3. Locate the last confirmed-good boundary.
4. Correlate client attempts with host and application evidence.
5. Apply the smallest corrective change.
6. Retest from the original client and verify the full user-visible outcome.

## Next Improvements

- Add a formal incident-report generator to NetWatch.
- Add explicit WireGuard peer-freshness summaries without exposing keys or endpoints.
- Add automated checks that distinguish application failure from firewall/reachability failure.
- Capture a sanitized dashboard screenshot for the public portfolio version.
