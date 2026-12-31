# Simulated incident report: password spraying against the API

**English** | [Español](INCIDENTE_2026-12-31_password_spraying.md)

> Controlled simulation against my own API, using non-existent accounts (`@agrolens.invalid`). The source IP is not published.

| Item | Detail |
|---|---|
| Date | December 31, 2026 |
| Incident | #1, `AgroLens - Password spraying contra la API` |
| Detected by | Microsoft Sentinel scheduled rule |
| Severity | Medium |
| MITRE ATT&CK techniques | `T1110.003` (Password Spraying) and `T1110.001` (Password Guessing) |
| Attack duration | 43 seconds |
| Time to incident | 7 minutes 39 seconds |
| Impact | None: no successful sign-ins |
| Classification | Benign Positive - Security Testing |
| Status | Closed |

Times are in Córdoba, Argentina (UTC-3).

## Summary

A single IP tried one password against 8 accounts and then 12 passwords against another account. Every attempt failed. The API locked the targeted account and Sentinel opened an incident. The investigation confirmed it was my own test.

## Timeline

| Time | Event | Source |
|---|---|---|
| 02:42:50 | First `login_fallido` (failed sign-in) | Log Analytics |
| 02:43:31 | Last `login_fallido`: 18 in total, across 9 accounts | Log Analytics |
| 02:43:32 | First `login_bloqueado` (lockout): the API answers `429` from attempt 11 against the same account | Log Analytics |
| 02:43:33 | Last event of the attack | Log Analytics |
| 02:50:29 | Sentinel creates incident #1 | Microsoft Defender |

## Investigation

**1. What did the IP do, and did it succeed?**

```kusto
let suspect = toscalar(AppTraces
    | where Message == "evento_seguridad login_fallido"
    | summarize n = count() by ip = tostring(Properties.ip_origen) | top 1 by n | project ip);
AppTraces
| where Message startswith "evento_seguridad"
| extend ev = tostring(Properties.evento), reason = tostring(Properties.motivo),
         same_ip = tostring(Properties.ip_origen) == suspect
| summarize n = count(), accounts = dcount(tostring(Properties.email_hash)),
    first_seen = min(TimeGenerated), last_seen = max(TimeGenerated) by ev, reason, same_ip
| order by first_seen asc
```

Results for the last 24 hours:

| Event | Reason | Count | Accounts |
|---|---|---|---|
| `login_fallido` | unknown user | 18 | 9 |
| `login_bloqueado` | email | 2 | 1 |

**2. What the data shows**

- There is no `login_exitoso` (successful sign-in): no account was compromised.
- Every event comes from the same IP. There are no other sources.
- The 9 accounts do not exist: no real user was targeted.
- The pace, 20 attempts in 43 seconds, points to a tool and not to someone who forgot a password.

**3. Conclusion**

The detection was correct. The activity matches a run of [`simular_fuerza_bruta.py`](../scripts/simular_fuerza_bruta.py), so it should be classified as a security test, not as a real attack or a false positive.

![Incident overview in Microsoft Sentinel](img/sentinel-incidente.png)

More screenshots in [Security detections](SECURITY_DETECTIONS.md#test-results).

## What I would do if it were real

1. Look for successful sign-ins from that IP and, if there are any, disable the account and reset its password.
2. Block the IP in the App Service access restrictions.
3. Look for the same pace from other IPs, since this attack is often distributed.
4. Notify affected users and ask them to change the password anywhere else they use it.

## Lessons learned

- **Three alerts for one attack.** The rule runs every 5 minutes over the last 15, so it sees the same attack several times. Grouping by IP kept them in a single incident.
- **Brute force did not open its own incident.** That rule lives in Azure Monitor and sends an email, but it was not in Sentinel. Fixed the same day.
- **A slow attack would go unnoticed.** The rule needs 5 accounts within 15 minutes. One attempt every 10 minutes would not trigger it.

## Follow-up: the new brute force rule

After this incident I added a Sentinel rule that looks for 8 or more failures from one IP on the same account within 15 minutes. I tested it the same day with another simulated attack:

| Time | Event |
|---|---|
| 05:02:59 | The rules finish deploying with Bicep |
| 05:03:42 | The attack starts: 15 attempts against a non-existent account |
| 05:04:09 | The API locks the account: 10 failed attempts and 5 blocked |
| 05:04:13 | The attack ends |
| 05:13:15 | Sentinel creates incident #2, `AgroLens - Fuerza bruta contra una cuenta` |

It took 9 minutes 33 seconds from the first attempt to the incident. There were no successful sign-ins, and the incident was closed with the same classification. This rule links the IP and also the targeted account, shown as `email_hash`.

![Brute force incident in Microsoft Sentinel, with the IP masked and the targeted account](img/sentinel-fuerza-bruta.png)

## Follow-up: the slow attack

The second new rule looks for an attacker who spreads the attempts to avoid notice. I tested it with 6 non-existent accounts and a pause of four and a half minutes between attempts.

| Time | Event |
|---|---|
| 08:45:27 | First attempt |
| 09:08:08 | Last attempt: 6 failures across 6 accounts |
| 10:03:15 | Sentinel creates incident #6, `AgroLens - Password spraying lento` |

The fast rule did not fire, because there were never 5 accounts within 15 minutes. Without the new rule, this attack would have gone unnoticed.

**The trade-off:** the incident came 55 minutes after the last attempt. The rule runs once an hour because it reviews 24 hours of logs. That delay is reasonable for a slow attack, but worth keeping in mind.

![Slow password spraying incident in Microsoft Sentinel, with the IP masked](img/sentinel-spraying-lento.png)

## Follow-up: compromised account

I also tested the two remaining rules, using [`simular_cuenta_comprometida.py`](../scripts/simular_cuenta_comprometida.py) and the demo account. The script fails 6 times, signs in with the right password and, with that session, requests other clients' fields and advisor features.

| Time | Event |
|---|---|
| 09:15:42 | First failed sign-in, 6 in total |
| 09:16:01 | Successful sign-in with the same account |
| 09:16:05 | First denied request: another client's field |
| 09:16:52 | Last denied request: 6 in total, 3 to other clients' fields and 3 to advisor features |
| 09:23:18 | Sentinel creates incident #3, `AgroLens - Intentos repetidos de acceso a recursos ajenos (IDOR)`, medium severity |
| 09:23:24 | Sentinel creates incident #4, `AgroLens - Inicio de sesión exitoso tras múltiples fallos`, high severity |

The API answered `403` to all 6 requests: no data from other clients was shown. The incidents appeared about 7 minutes after the activity they detect.

**What I learned:** both incidents belong to the same attack, but Sentinel shows them separately. The sign-in rule identifies the account by `email_hash` and the access rule uses `usuario_id`, so they look like two different accounts. An analyst would have to link them by IP and time. I changed the access rule to use `email_hash` too, a field the API was already logging.

I deployed the change and repeated the test. I signed in at 10:12:07 and Sentinel created incidents #7 (10:18:54) and #8 (10:18:59). There are still two, one per rule, but both now show the same account and the same IP, so it is clear at a glance that they belong to the same attack:

![Incidents 7 and 8 side by side, showing the same account](img/sentinel-misma-cuenta.png)

**Another lesson:** I closed incident #3 ten minutes after it opened, while the rule was still reviewing those events, and Sentinel created a duplicate (#5). Before closing an incident, wait for the rule window to pass.

![Successful sign-in after multiple failures incident, high severity, with the IP masked](img/sentinel-cuenta-comprometida.png)

![Access to other clients' resources incident, with the IP masked](img/sentinel-acceso-ajeno.png)

## Improvements

- [x] New passwords of 12 characters or more, hashed with 600,000 iterations.
- [x] Logging of new users, role changes and password changes.
- [x] Brute force rule in Sentinel as well, deployed with [`sentinel.bicep`](../infra/sentinel.bicep) and tested.
- [x] Rule for slow attacks: distinct accounts per IP over 24 hours, deployed and tested.
- [x] Test the rules for successful sign-in after failures (`T1078`) and access to other clients' fields (`T1213`).
- [x] Use the same account identifier across the rules, to link incidents from the same attack.
