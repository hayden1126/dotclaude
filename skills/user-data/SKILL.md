---
name: user-data
description: Use when adding sign-up or any form that collects personal data, marketing or bulk email, a subscription or free trial, account deletion or data export, or file uploads, however small the change.
---

# User data

A newsletter with no unsubscribe link, a Subscribe button that never says it renews, and a waitlist form with no privacy link all pass every test. Nothing in the diff shows what the law or the user needed. So these are built by default.

## Core rule: build these by default and say so in your reply

Never offer them as options, and never leave them as a risk for the user to decide on.

**Marketing or bulk email** (a newsletter, an announcement, a campaign: anything not tied to one user's own transaction):
- Send it only to users who opted in.
- Every message carries an unsubscribe link that works in one step without signing in, and stops the next send.
- Every message carries the sender's postal address.
- A receipt, a password reset or a sign-in link is transactional and needs neither.

**A subscribe or free-trial button:**
- Beside the button, before any payment step: the price, the period, that it renews until the user cancels, and a link to where they cancel.
- Any consent box starts unticked.
- Build the online cancel page if the app has none: cancelling online is as easy as subscribing.

**A form that collects personal data** (a waitlist, a newsletter box, a contact form, a sign-up): a link to the privacy policy at the form. If the app has no privacy page, say so in your reply.

Example reply line: "Each newsletter carries an unsubscribe link that works without signing in and your postal address from the company settings, and goes only to users who opted in."

If `.claude/practices/user-data.md` exists in the repo, read it first. Its repo rules win over the defaults here.

## The rest, by default

- Deleting an account removes the user's rows, sessions and uploaded files, in one transaction where it can (LEG-11).
- An export returns the user's own data, and never password hashes, tokens or other users' rows (LEG-11).
- Ask before building for under-13 users: it needs a written decision (LEG-12).
- After a subscription starts, email the terms and how to cancel (LEG-31).
- Before accepting uploads, the site needs a DMCA agent and a takedown page (LEG-40).
- Mail to EU or UK recipients needs prior opt-in under their rules (LEG-21).

## Gate rules

- **Gate rule LEG-20: marketing email carries an unsubscribe link and a postal address.**
- **Gate rule LEG-30: a subscribe button shows its renewal terms and the way to cancel.**
- **Gate rule LEG-10: a form that collects an email links the privacy policy.**

The engine denies each at the edit, once per file, tells you at the commit, and denies the push.

## When the hook stops an edit

`[practices:L2:user-data:<id>:<path>]` names the rule. Add what it asks for and say so. When the file already has it in words the pattern misses, or the guard sits in another file (a parent page holds the privacy link, a shared footer holds the address), resend, or add `practices-allow: <id> <reason>`. A transactional email (a receipt, a reset) is a false match for LEG-20: resend.
