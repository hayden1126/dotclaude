# A guide someone else's Claude will follow

One file, sent to the person. Their Claude reads it, and they run the script.

1. **Open with the rules for their Claude:** never run the password manager's tool or the script, never ask for a key, never open a file that holds a key. Their setup has none of our guards, so these lines are the only ones.
2. **Say what it is for,** what it changes, and what it leaves alone.
3. **Put the script in as the block `admin-kit paste` prints.** It carries its own check, so nothing has to be extracted, and the person pastes it into their own terminal.
4. **Expect their tools, folders and names to differ.** Send two blocks. The first only lists titles and usernames (a job whose `steps` returns an empty list and whose `old_key` returns None). Their Claude proposes a plan from what it printed, and the person agrees to it and sends it back. You make the second block from that plan, since a block edited by hand no longer runs.
5. **Compare with what is already there,** so that two people moving the same things don't make duplicates.
6. **Say how to check the result from the other side.** An accepted invite is not yet a visible vault.
7. **End with what to send back** and to whom: counts and titles, never a key.

Read it once as the other person: every name, link and folder in it has to exist for them.
