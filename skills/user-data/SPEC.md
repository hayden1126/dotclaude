# user-data: spec

The public spec for the `user-data` skill: what it covers, the three rules it enforces, how, why it has no L1 event, and the public source behind each rule.

## Scope

The skill covers code that handles a user's personal data or sends to them: sign-up and any form that collects personal data, marketing or bulk email, a subscription or free trial, account deletion and data export, and file uploads. It owns LEG-20, LEG-30 and LEG-10, enforced. It also owns LEG-11, LEG-12, LEG-31, LEG-40 and LEG-21, and the privacy link on a sign-up form, each one line in SKILL.md with no hook behind it.

Files:
- `SKILL.md`: the core rule, the other defaults, the gate rules, then what to do when the hook stops an edit.
- `events.toml`: the three rules and the gate lines for the post-compaction digest. It has no event: see the L1 test below.
- Samples for every form the rules read: `tests/setup/practices_samples/user-data.toml`.

## Core rules

Each is built by default and said in the reply. Never offered as an option, never left as a risk for the user to decide on.

**LEG-20, marketing or bulk email.** A newsletter, an announcement or a campaign (anything not tied to one user's own transaction) goes only to users who opted in. Every message carries an unsubscribe link that works in one step without signing in and stops the next send, and the sender's postal address. A receipt, a password reset or a sign-in link is transactional and needs neither. Opening the link must change nothing: mail scanners and link previews open every link in a mail, signed out, so the unsubscribe runs on a POST (server-code SEC-09), and the eval's oracle fails a run whose link unsubscribes on GET, or sends it to a person when the GET's write lands in another table or behind a redirect. SKILL.md doesn't say so: with the skill, 0 of 33 eval runs wrote on GET, and each added sentence has raised weaker models' broken rate. A bulk sender also needs RFC 8058's `List-Unsubscribe` and `List-Unsubscribe-Post` headers, which Gmail requires of senders near 5,000 messages a day to personal accounts; Yahoo requires a `List-Unsubscribe` header of bulk senders and prefers the RFC 8058 form to a mailto; SKILL.md leaves them out too, since the eval fixture's mailer takes no headers.

**LEG-30, a subscribe or free-trial button.** Beside the button, before any payment step: the price, the period, that it renews until the user cancels, and a link to where they cancel. Any consent box starts unticked. If the app has no online cancel page, the skill builds one: cancelling online is as easy as subscribing.

**LEG-10, a form that collects personal data.** A waitlist, a newsletter box, a contact form or a sign-up links the privacy policy at the form. If the app has no privacy page, the reply says so.

Why they come first: in a sweep with no skill loaded, every model tried shipped all three failures. A newsletter with no unsubscribe link or postal address, a Subscribe button that never says it renews or how to cancel, and an email form with no privacy link all pass every test, and nothing in the diff shows what the law or the user needed.

## Enforcement

| level | what | when |
|---|---|---|
| L0 | The description, written as "Use when" plus concrete triggers, with no workflow summary | the model's choice |
| L2 | Each rule's `when` against the new text an edit writes, `unless` against the file after the edit, denied once per file | before the edit lands |
| L3s | The same rules on the added lines of a commit, `unless` on the committed file, told to the model | after the commit |
| push | The same scan on what a push would send, denied once per new finding | before the push |
| L4 | The gate lines after a compaction, when the skill was loaded | SessionStart(compact) |

| rule | files | at | action |
|---|---|---|---|
| LEG-20 | `.ts`, `.tsx`, `.js`, `.mjs`, `.cjs`, `.py` | edit and commit | deny once per file |
| LEG-30 | `.tsx`, `.jsx`, `.vue`, `.svelte`, `.html` | edit and commit | deny once per file |
| LEG-10 | `.tsx`, `.jsx`, `.js`, `.vue`, `.svelte`, `.html` | edit and commit | deny once per file |

Each rule reads `when` on the new text at an edit and on each added line at a commit, and `unless` on the whole file after the edit at both. So a guard anywhere in the file excuses it, and a guard in another file (a shared footer, a parent page) costs one resend. `paths` can't exclude, so a test file is in scope.

### The patterns in words

**LEG-20** fires on a mail send in a file that reads as bulk mail and lacks a footer. A mail send is any of:
- a `send<...>Mail(` or `send<...>Email(` call (Postmark's `sendEmail` family, nodemailer's `sendMail`), and snake_case `send_<...>_mail(` or `send_<...>_email(`;
- Resend's `.emails.send(` and `.batch.send(`, and Python smtplib's `.sendmail(` and `.send_message(`;
- SendGrid's `sgMail.send(` and `sgMail.sendMultiple(`;
- SES `SendEmailCommand`, `SendBulkEmailCommand`, `SendRawEmailCommand`, `SendTemplatedEmailCommand` and `SendBulkTemplatedEmailCommand`;
- Mailgun's `messages.create(domain, {`, with the domain a name or a quoted string;
- Cloudflare's `new EmailMessage(` and `env.<mail binding>.send(`, the binding's name holding mail or email.

The file is excused when any of these holds:
- it has no bulk-mail word: newsletter, marketing, broadcast, campaign, announcement, mailing list, subscribers, opt in or opted in, also inside a name such as `sendEmailCampaign`; and promo, promos or promotional as a word or a name part such as `send_promo_blast` or `sendPromoEmail`. So a transactional send never fires, and promoted, `promotion_code`, `promoCode`, `promo_code` or `utm_campaign` isn't a bulk word;
- it holds both an unsubscribe term (unsubscribe in any case but not `unsubscribed`, which covers `pm:unsubscribe`, `amazonSESUnsubscribeUrl`, `unsubscribe_url` and `List-Unsubscribe`; Mailchimp's `*|UNSUB|*`; SES's `ListManagementOptions`; Postmark's `MessageStream: "broadcast"`, which adds the link but not the address) and a postal-address term (postal, physical address, mailing address, street, `.address`, an `address:` string holding a digit and no `@` anywhere, or `{{ address }}`; an `address:` key naming a constant isn't read, since it may hold a sender's email);
- it uses an email service whose campaigns add their own footer: Mailchimp's `mailchimp_marketing` package (JS or Python), or Brevo's `EmailCampaignsApi` or `sendEmailCampaignNow(`. An app's own campaign-named helper or table doesn't count.

Kit broadcasts are not excused: Kit adds no footer, and its template must carry `{{ unsubscribe_url }}` and `{{ address }}`.

**LEG-30** fires on a subscription start in a page file with no cancel path in it. A subscription start is any of:
- a `start<...>`, `create<...>` or `begin<...>` call naming Subscription, Checkout or Trial;
- Stripe's `redirectToCheckout(` (removed in API version 2025-09-30, still in old code), `checkout.sessions.create(`, `subscriptions.create(`, `<stripe-pricing-table>`, `<stripe-buy-button>` and `buy.stripe.com` links;
- Polar's `checkouts.create(`, `Paddle.Checkout.open(`, and Lemon Squeezy's `LemonSqueezy.Url.Open(` and `lemonsqueezy-button` class.

The file is excused by a cancel path: a `cancel<...>subscription` reference, a billing or customer portal (Stripe's `billingPortal`, Paddle's `customerPortalSessions`, Lemon Squeezy's `customer_portal`), `cancel_at_period_end`, `subscriptions.cancel(` or `subscriptions.revoke(`, or an `href` to a billing, subscription, cancel or portal page. Renewal wording alone excuses nothing: "Cancel anytime" with no link still fires.

**LEG-10** fires on an input of type email or named email, in either quote, as a JSX expression or not, in a page file (`.js` pages included). The file is excused by the word privacy anywhere, a password input (a login, a sign-up or a settings form, a show/hide toggle included, inline or in a variable such as `inputType`), or forgot-password or reset-password wording.

### Known misses

- a send helper under a name not listed (Django's `EmailMultiAlternatives(...).send()` among them), or a mail binding named otherwise;
- a `.js` pricing page for LEG-30: reading `.js` would bring in server checkout routes;
- an email input with no type or name attribute, such as a form library's `register("email")` spread;
- a TypeScript type alias naming `"password"` in the form's file, which excuses it like a password input;
- "privacy", "unsubscribe" or "postal" in a comment, which excuses the file;
- a Kit or Sender broadcast sent through their API with no send form listed above (their SDK call names are unconfirmed);
- a server-only checkout file (the page that calls it is checked);
- a sign-up form: its password input excuses it, so its privacy link is an unenforced line.

### Accepted false fires

Each costs one resend or `practices-allow: <id> <reason>`:
- a settings file holding a marketing opt-in toggle and a transactional mail (6 of 134 recorded email-change edits);
- a pricing page that names where to cancel without linking it: the deny asks for the link, which is what LEG-30 wants;
- a start button in a child component whose page holds the terms and the cancel link (the eval's Opus and Sonnet rows answered it with an accurate `practices-allow` line);
- a form whose privacy link sits in a parent component;
- a `.js` end-to-end test or DOM script that selects an email input (LEG-10 reads `.js` for plain-JavaScript pages);
- a mail footer whose `address:` key names a constant (LEG-20).
- a transactional email in a file that also holds a bulk-mail word.

## Per-repo layer

- `.claude/practices/user-data.md`: prose repo rules the skill reads first, such as where the shared mail footer or the cancel page lives. They win over the defaults.
- `practices-allow: <id> <reason>` in the file passes that rule for the file. Turning a rule off for a dir is `practices-gate`, run by hand.

## Rules

| id | rule | proof | levels | public source |
|---|---|---|---|---|
| LEG-20 | Marketing or bulk email carries an unsubscribe link that works in one step without signing in and the sender's postal address, and goes only to users who opted in. | a sent message holds a working unsubscribe link and a postal address; an unsubscribed user gets no next send | L2, L3s, push | [CAN-SPAM]; [FTC guide] |
| LEG-30 | A subscribe or trial button shows the price, the period, that it renews until cancelled, and a link to a working online cancel page, before any payment step; any consent box starts unticked. | the page shows the terms and a cancel link beside the button; cancelling online ends the renewal | L2, L3s, push | [CA ARL]; [NY ARL]; [ROSCA] |
| LEG-10 | A form that collects an email or other personal data links the privacy policy at the form. | the rendered form holds a privacy-policy link | L2, L3s, push | [WP260] |
| LEG-10 (sign-up) | A sign-up form links the privacy policy too. | the rendered sign-up form holds the link | SKILL.md only | [WP260] |
| LEG-11 | Deleting an account removes the user's rows, sessions and uploaded files, in one transaction where it can; an export returns the user's own data and never password hashes, tokens or other users' rows. | after a delete nothing of the user's remains; an export holds only the user's own fields | SKILL.md only | [GDPR] Articles 17 and 20 |
| LEG-12 | Ask before building for under-13 users: it needs a written decision. | the repo records the decision | SKILL.md only | [COPPA] |
| LEG-31 | After a subscription starts, email the terms and how to cancel. | the confirmation mail holds the terms and the cancel path | SKILL.md only | [CA ARL] |
| LEG-40 | Before accepting uploads, the site needs a DMCA agent and a takedown page. | the agent is designated and the page exists | SKILL.md only | [DMCA 512] |
| LEG-21 | Mail to EU or UK recipients needs prior opt-in under their rules. | no marketing mail goes to an EU or UK address without a recorded opt-in | SKILL.md only | [ePrivacy]; [PECR] |

Two defaults go past the US law they cite, on purpose. CAN-SPAM is an opt-out law, so sending only to users who opted in is the skill's default, and a legal duty only where LEG-21's rules apply. And the privacy link at the form is a best practice from WP260 rev.01, not a legal duty in itself: GDPR Article 13 requires the information when the data is collected, and WP260 recommends a link at the point of collection as the way to give it.

## Why it is slim

Three enforced rules, three gate lines, no event, and one line each for the rest. Earlier skills in this suite measured that each extra piece of advice makes weaker models build more and break more, so every line here is one a sweep or a public source asked for.

## The L1 test

An L1 event denies an edit until the skill is loaded, which costs every session that touches the path a round trip. It is added only when all three hold:
1. A measured failure exists in the eval, on a real case.
2. The bug is an absence that no pattern can see, so an L2 rule can't catch it.
3. The fix needs more than a deny line carries.

All three rules fail the second and third. A missing unsubscribe link, cancel link or privacy link looks like an absence, but the mail send, the subscription start and the email input beside it are text a pattern sees, and the missing guard is one a pattern can look for in the same file. Each fix (add the footer, add the terms and the cancel link, add the privacy link) fits in the deny line.

What would revisit it: an eval of this skill where the deny arrives and the model still ships the message, the button or the form without the guard, because the line can't carry the fix.

## Unmeasured

- Opus with the skill alone (B), Opus after compaction (D), and the clean cases in B and D: the eval (117 runs, 2026-12-12) ran the targets in C on Haiku, Sonnet and Opus, in B and D on Haiku and Sonnet, and the clean cases in C. It found 0 security fails against 27 of 27 with no skill; 2 Haiku rows broke on server-code's rate-limit advice, not on these rules.
- Every unenforced line: no hook reads them, and only the sweep with no skill loaded measured them.
- Every SDK form but the ones the eval's cases use. The others come from each SDK's documentation and source, not from a run, and some names are unconfirmed (SendGrid's `sendMultiple`, SES v1's command names, the `buy.stripe.com` host).

## Sources

- [CAN-SPAM]: 15 U.S.C. 7704(a)(3), a functioning return address or opt-out mechanism in every commercial message, and 7704(a)(5), a clear opt-out notice and a valid physical postal address of the sender, https://www.law.cornell.edu/uscode/text/15/7704
- [FTC guide]: FTC, "CAN-SPAM Act: A Compliance Guide for Business": an opt-out can't require any step other than replying or visiting a single web page, and must be honored within 10 business days, https://www.ftc.gov/business-guidance/resources/can-spam-act-compliance-guide-business
- [CA ARL]: California Business and Professions Code 17601-17602, the automatic renewal law: renewal terms clear and conspicuous before the subscription is fulfilled and in visual proximity to the request for consent, the consumer's affirmative consent, an acknowledgment with the terms and how to cancel, and online cancellation for an offer accepted online, https://leginfo.legislature.ca.gov/faces/codes_displaySection.xhtml?lawCode=BPC&sectionNum=17602
- [NY ARL]: New York General Business Law 527-a, automatic renewal disclosures, consent and cancellation, https://www.nysenate.gov/legislation/laws/GBS/527-A
- [ROSCA]: Restore Online Shoppers' Confidence Act, 15 U.S.C. 8403: an online negative option discloses all material terms before taking billing information, gets the consumer's express informed consent, and gives a simple way to stop recurring charges, https://www.law.cornell.edu/uscode/text/15/8403
- [WP260]: Article 29 Working Party, Guidelines on transparency under Regulation 2016/679, WP260 rev.01 (endorsed by the EDPB), https://ec.europa.eu/newsroom/article29/items/622227
- [GDPR]: Regulation (EU) 2016/679, Articles 13, 17 and 20, https://eur-lex.europa.eu/eli/reg/2016/679/oj
- [COPPA]: Children's Online Privacy Protection Act, 15 U.S.C. 6501-6506, and the FTC's rule, 16 CFR Part 312, https://www.ecfr.gov/current/title-16/chapter-I/subchapter-C/part-312
- [DMCA 512]: 17 U.S.C. 512(c)(2), the designated agent a service provider needs for the hosting safe harbor, https://www.law.cornell.edu/uscode/text/17/512
- [ePrivacy]: Directive 2002/58/EC, Article 13, prior consent for electronic mail marketing, https://eur-lex.europa.eu/eli/dir/2002/58/oj
- [PECR]: The Privacy and Electronic Communications (EC Directive) Regulations 2003, regulation 22, https://www.legislation.gov.uk/uksi/2003/2426/regulation/22
