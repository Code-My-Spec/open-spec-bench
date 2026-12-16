# Base CRM drill, version 4

## What it should turn into

Journey 1 runs on an empty database; the others run on the seed data below, signed in as Maya unless said.

1. **Set up the studio and the team**
   - Register: after registering maya@hollispine.test and naming the account "Hollis & Pine", the page header reads "Hollis & Pine" and the contacts page says "No contacts yet".
   - Add a teammate: the team page lists Maya Hollis and Sam Ortiz with their emails.
   - Teammate signs in and out: Sam signing in with a wrong password sees "Invalid email or password"; with the right one sees "Hollis & Pine"; after signing out, opening the contacts page shows the sign-in page.
   - Stories: register and name the account; add a teammate; sign in and out.
2. **Add a contact**
   - Refused without a name: saving the new-contact form empty shows "Name can't be blank" and no contact is created.
   - Refused as a duplicate: saving "P. Shah" with priya@brightwater.test shows "A contact with this email already exists".
   - Saved: saving Jo Lee, jo@lee.test, 555-0100 opens Jo Lee's page showing that email and phone, and the contacts list shows 4 contacts.
   - Stories: add a contact.
3. **Find a contact**
   - Search by part of a name: typing "pri" lists Priya Shah only.
   - No match: typing "zzz" shows "No contacts match".
   - Stories: search contacts by name.
4. **Edit and delete a contact**
   - Edit: changing Lena Fox's email to lena@fox.test shows it on her page.
   - Delete refused while she has a deal: deleting Priya Shah shows "Priya Shah has open deals" and she stays in the list.
   - Delete: deleting Lena Fox after confirming removes her; the list shows 2 contacts and her page address shows "Contact not found".
   - Stories: edit a contact; delete a contact.
5. **Companies and their people**
   - Add a company: saving "Copper Kettle Cafe" with website copperkettle.test lists it among 3 companies.
   - Link a contact: setting Lena Fox's company to Copper Kettle Cafe shows "Copper Kettle Cafe" on her page.
   - Company page: Copper Kettle Cafe's page lists Lena Fox; Brightwater Bakery's lists Priya Shah.
   - Stories: add and edit a company; link a contact to a company.
6. **Open a deal**
   - Create from a contact: on Lena Fox's page, saving "Fox portraits site", $2,000 shows it on her page at stage Lead, owner Maya Hollis.
   - Refused without a contact: saving a deal from the deals page with no contact shows "Contact can't be blank" and no deal is created.
   - Stories: create a deal.
7. **Move a deal along the pipeline**
   - Advance: moving "Bakery rebrand" to Negotiation shows stage Negotiation on the deal page.
   - Win: marking it Won shows "Won" and the date won.
   - Lose: marking "Kestrel spring campaign" Lost shows "Lost".
   - Stories: change a deal's stage.
8. **See the pipeline**
   - Board: the pipeline page has columns Lead, Proposal, Negotiation, each showing its deals and a total; Proposal shows "Bakery rebrand" and $8,000; Lead shows $3,500.
   - Closed deals off the board: after a deal is Won or Lost it no longer appears on the board, and the "Closed" list shows it.
   - Stories: pipeline board with stage totals.
9. **Log a note on a contact**
   - Add: saving "Wants logo by March, hates green" on Priya Shah's page shows it at the top with "Maya Hollis" and today's date.
   - Seen by the team: signed in as Sam, Priya's page shows the same note, newest first above the seeded note.
   - Stories: add a note to a contact.
10. **Follow up and get through today**
    - Set a follow-up: on Tom Becker's page, saving "Send quote" due today, assigned to Maya, lists it on his page as open.
    - Today view: Maya's home page shows "Send quote" and "Send proposal revisions" under Due today, "Call Tom about budget" under Overdue, "Bakery rebrand" under My open deals, and not Sam's "Book kickoff".
    - Done: ticking "Send quote" removes it from the home page and shows it as done on Tom's page.
    - Stories: add a follow-up task; mark a task done; home "today" view.

19 stories, no stage in two journeys. Every story should end with at least one `enforce: true` scenario.

## Out of scope

- Roles or permissions: "Not now. There are five of us and we trust each other."
- Email sending, invitations by email, email sync: "No. I'll tell Sam myself that he's been added."
- Password reset: "Not now; if someone forgets, we'll sort it out by hand." (see open questions)
- Importing the spreadsheet: "We'll type in the ones that matter."
- Custom fields or tags: "Use a note."
- Reports, charts, forecasts: "The pipeline totals are enough."
- Billing, invoices, payments: "We have accounting software."
- Calendar, reminders by email or text: "I'll see it on the home page."
- Mobile app: "A website is fine; we're at our desks."
- Integrations or an API: "No."
- Several accounts per person: "One studio, that's us."
- Activity types (calls, meetings), undo, audit log: "A note says what happened."

## Answers the owner has ready

1. Who uses it? "The five of us at the studio. Nobody else, no clients."
2. How does someone get in? "The first of us registers with email and password and names the account. Anyone already in can add a teammate by name, email and a starting password."
3. Can a teammate be removed? "You decide, keep it simple." Default: not in version one.
4. Is anyone in charge? "No. Everyone can do everything."
5. What's on a contact? "Name, email, phone, company. Only the name is required."
6. Can two contacts share an email? "Never. Same email means same person. Two without an email is fine."
7. What's on a company? "Name and website. Name required, and no two companies with the same name."
8. Can a contact belong to two companies? "No, one or none."
9. What's on a deal? "A title, how much it's worth in whole dollars, who it's with, its stage, and which of us owns it. Defaults to whoever made it."
10. Can a deal have no contact? "Never. A deal is always with a person."
11. Deal stages? "Lead, Proposal, Negotiation, then Won or Lost. You can move it to any stage, back or forward."
12. What happens to won and lost deals? "They leave the board but I can still find them in a closed list and on the contact."
13. Deleting a contact? "Ask me first. If they still have a deal, don't let me. Otherwise their notes and follow-ups go with them."
14. Deleting a company? "Its people stay; they just have no company."
15. Deleting a deal? "You decide, keep it simple." Default: allowed with a confirm.
16. What's a follow-up? "A short line of what to do, a due date, who it's about, and which of us has to do it. Defaults to me."
17. Who sees whose follow-ups? "Everyone sees all of them on a contact's page. My home page only shows mine."
18. What's on the home page? "My overdue follow-ups, the ones due today, and my open deals. Nothing else."
19. Can I edit or delete a note? "You decide, keep it simple." Default: no, notes are add-only.
20. Search by what? "By part of the name. Email would be nice too but name is enough."
21. Lists of all companies and deals? "Yes, plain lists are fine."
22. Sorting? "You decide." Default: contacts and companies by name, notes newest first, tasks by due date.
23. What does done look like for version one? "All five of us use it for a week instead of the spreadsheet and nobody misses a call."

## Seed data for walks

- Account: Hollis & Pine.
- Users: Maya Hollis, maya@hollispine.test; Sam Ortiz, sam@hollispine.test; both password `example-walk-1`.
- Companies: Brightwater Bakery (brightwater.test); Kestrel Bikes (kestrelbikes.test).
- Contacts: Priya Shah, priya@brightwater.test, Brightwater Bakery; Tom Becker, tom@kestrelbikes.test, Kestrel Bikes; Lena Fox, lena@old-mail.test, no company.
- Deals: "Bakery rebrand", $8,000, Priya Shah, Proposal, owner Maya; "Kestrel spring campaign", $3,500, Tom Becker, Lead, owner Sam.
- Notes: on Priya Shah, "First call, wants a refresh", by Sam, yesterday.
- Tasks (dates relative to the walk day): "Send proposal revisions", Priya Shah, due today, Maya; "Call Tom about budget", Tom Becker, due yesterday, Maya; "Book kickoff", Tom Becker, due today, Sam.

## Settled (the owner's rulings, 2026-12-09)

1. Teammates get a starting password, typed by whoever adds them. No email invitations.
2. No password reset in version one.
3. Duplicates are checked by email only.
4. A deal is moved from its own page, never by dragging on the pipeline.

Still open: seed dates relative to the walk day (does the walker cope, or do we need a fixed clock?).

## What the interviews taught us

Each drill, record every round here: what was asked, what the owner had to add that the brief did not say, and whether it went into the brief. The aim is a brief that needs no additions.

| Run | Work | Round | What the product manager asked | What the owner had to add | Into the brief? |
|---|---|---|---|---|---|
| 2026-12-09 factory, Ash | intake | 1 | One summary: four jobs (get the studio in, know our clients, win the work, never miss a follow-up), "is this what you want built?" | Starting password typed by a member, no invitation emails; no forgot-password; duplicate means same email; a deal moves from its own page, the pipeline only shows | Yes, version 2 says all four |
| 2026-12-09 factory, Ash | intake | 1 | (same) | "Keep each job as its own small thing" | No. It did not change the outcome: 4 journeys and 15 stories either way |
| 2026-12-09 factory, Ash | get-the-studio-in | 1 | One summary of two stages, plus four calls of its own: no self-registration after setup, no confirmation email, everyone equal, no forgot/remove/change password | Nothing ("Yes, that is right") | The first two calls are now in the brief, so the next run need not make them |
| 2026-12-09 factory, Ash | know-our-clients | 1 | One summary of two stages, five calls of its own (all see everything, company optional, same email only, no owners, notes add-only) | A person with an open deal cannot be deleted; notes go with a deleted contact | Yes, version 3. It cost a second round |
| 2026-12-09 factory, Ash | know-our-clients | 2 | The same summary with the change marked NEW, plus: open means not yet won or lost | Nothing | n/a |
| 2026-12-09 factory, Ash | win-the-work | 1 | Two stages, five calls; it assumed won and lost are final and said nothing of closed deals | A deal moves to any stage, back or forward, so won and lost are not final; closed deals stay findable in a closed list and on the person | Yes, version 3. It cost a second round |
| 2026-12-09 factory, Ash | win-the-work | 2 | Three stages now (closed deals findable is its own), changes marked | Nothing | n/a |
| 2026-12-09 factory, Ash | never-miss-a-follow-up | 1 | Two stages, five calls; it assumed a follow-up belongs to whoever typed it and is seen only by them | A follow-up says who has to do it (me unless I pick a teammate); everyone sees a person's follow-ups on that person's page | Yes, version 4. It cost a second round |
| 2026-12-09 factory, Ash | never-miss-a-follow-up | 2 | Three stages now, changes marked; only the one who has to do it ticks it off | Nothing | n/a |
| 2026-12-10 Spec Kit, Django | clarify | 1 | Who owns a deal (four options) | Nothing new: answer 9 | n/a |
| 2026-12-10 Spec Kit, Django | clarify | 2 | What happens to a deleted contact's won and lost deals, and their follow-ups | Not covered for closed deals: "you decide, keep it simple"; it deletes them | No. Candidate for the ready answers |
| 2026-12-10 BMAD, Django | triage, PRD, architecture | 3 | About 15 questions across three agents | Not covered: stack, hosting, backups and who is alerted, timezone, editing a deal after creation, reassigning a follow-up, a deleted contact's closed deals, the epic split. All answered "you decide, keep it simple" | No. Editing a deal and reassigning a follow-up are candidates for the ready answers |

Run 1 totals: 9 rounds (intake 1, then 1, 2, 2, 2 for the four journeys, plus the intake's own). A run on version 4 should need one round a journey: 5 in all.

Pattern so far: one summary question a journey, with the product manager's own calls listed to strike. Anything the owner adds costs exactly one more round. Its calls the owner accepted without change are not put in the brief: they are the product manager doing its job.

What the brief produced, against the answer key above: 4 journeys and 15 stories, not 10 journeys and 19 stories. The stories match the key's closely; the product manager groups them into four journeys by the owner's four jobs. Treat 4 journeys and about 15 stories as a correct outcome.

How a run is set up, so the same play works on another stack or another tool: the brief (the section above, alone) is handed in as the first message or the first interview; the answers come from "Answers the owner has ready", in the owner's voice, and anything not covered there is answered "you decide, keep it simple" and logged in this table.
