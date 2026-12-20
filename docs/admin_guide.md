# Administrator Guide for the Conference Management System

This document describes how to use the administrative part of the conference management system. It is intended for website administrators responsible for reviewing participant submissions, publishing conference content, editing the public website, managing the conference schedule, and generating conference documents.

The system can host multiple conferences at the same time. Each conference has its own website, its own data, and its own documents. The administrative interface described in this guide always administers the conference whose website it was opened from. Creating conferences themselves is done in the Django administration; their basic facts (title, dates, location, badge title, card and hero photos) are edited in the admin panel. See the **Managing Multiple Conferences** chapter.

## Access to the Administrative Interface

### Open the Admin Area

The entry point to the administrative interface is located in the footer of the conference website.

> **Warning:** The admin panel is best used on a desktop or large screen. On smaller screens, the interface may be harder to navigate.

![Footer with administration link](./assets/footer1.png)

1. Open the conference website.
2. Scroll to the footer.
3. Select the administration link.
4. Sign in with one of the methods offered in the login window (see below).

![Admin Modal](./assets/adminmodal.png)

### Sign in with GitLab

Select **Sign in with GitLab** to sign in with the university GitLab. The browser redirects to the GitLab website and asks for the GitLab credentials there, and then returns to the conference website. The admin panel of the conference opens automatically after a successful sign-in when the account has access to that conference; otherwise the site shows a "You do not have access to this conference" notice.

GitLab is the standard way to sign in. Which options the login window offers depends on the deployment: when password sign-in is switched off, the login window shows only the GitLab button, and when GitLab sign-in is switched off, it shows only the username and password form. The optional password method is described in **Special Account Sign-in** below.

A successful sign-in establishes the session for both administrative interfaces. The conference admin panel is authorized per conference: the account must be listed as a conference manager for that conference. The Django administration, used for creating conferences and granting access, is reserved for superusers and is not needed for day-to-day conference management.

### Special Account Sign-in

When the deployment offers it, the login window shows a username and password form. When GitLab sign-in is enabled as well, the form is available inside the **Special account** section, which is open by default so browser password managers such as KeePassXC can recognize the fields; you can collapse the section when you do not need it. When GitLab sign-in is disabled (a password-only deployment), the login window shows the form directly instead. It signs in a local account that was created by an administrator in advance; it never creates new accounts.

This method is kept for testing, for demo deployments, and as a fallback for the case when GitLab is unavailable. It can be disabled on the deployment; when it is disabled, the form does not appear in the login window at all.

### Leave the Admin Area

You can leave the administrative part of the website in two ways:

- Select **Logout** in the admin panel header or in the Django administration. This ends the sign-in on the server and clears both the website admin panel session and the Django administration session, so the session cannot be reused; a new sign-in is required to return.
- Select **View site** in the admin panel header. This opens the public conference website and keeps the sign-in active.

The logo in the admin panel header does not leave the admin area: it returns you to the admin panel root.

## Administrator Accounts

### How Administrator Access Works

Signing in with GitLab uses the university GitLab account, but the sign-in only proves who the person is. It never decides which conferences that person may administer: access is always granted manually, per conference, by a superuser in the Django administration. Membership in GitLab groups or projects has no effect, and matching e-mail addresses never connect accounts automatically.

Access is granted by creating a **conference manager** entry: a row that pairs one user account with one conference. That row allows the person to open the conference's admin panel and edit its data. It grants nothing on any other conference.

Two rules follow:

- `is_staff` alone grants no conference access. It only allows a user to open the Django administration, which is a superuser tool; the conference website's admin panel authorizes by conference manager grant.
- Superusers can administer every conference, including conferences they are not a member of.

A person who signs in with GitLab for the first time gets a new user account in the system, without access to any conference. An administrator who previously signed in with a username and password, and now signs in with GitLab, gets a separate new account; the two can be linked (see **Linking a GitLab Account to an Existing Administrator Account** below).

### Give a New Administrator Access

1. Ask the person to open the conference website, enter the admin area, and sign in with GitLab once. This creates their user account; the site shows a "You do not have access to this conference" notice.
2. Open the Django administration at `<root>admin/` (for example, `https://mmg-webapps.fjfi.cvut.cz/conference/admin/`) and sign in as a superuser.
3. Open **Users** and find the newly created account (it carries the GitLab username).
4. Open **Conference managers**, select **Add conference manager**, choose the conference and the user, and save.

The person can now sign in with GitLab and use the admin panel of that conference. Repeat the manager-grant step for every conference the person should manage.

### Linking a GitLab Account to an Existing Administrator Account

When an existing administrator starts signing in with GitLab, the first GitLab sign-in creates a new, separate account. The system does not merge the two automatically, because a matching e-mail address is not considered proof of identity. The link can be completed by hand in the Django administration:

1. Sign in with GitLab once, so the new account exists.
2. Open the Django administration and open **Social accounts**. Find the GitLab entry of the new account.
3. Change the **User** of that GitLab entry to the existing administrator account and save. GitLab sign-ins now open the existing account, with its conference manager grants.
4. Open **Users** and delete the leftover account created by the first GitLab sign-in, if nothing references it.

Alternatively, the server operator can run a linking command on the backend; see the deployment guide.

> **Warning:** Linking only decides which account GitLab sign-ins open. It does not copy or change the conference manager grants of either account.

## Admin Panel Overview

After a successful login, the system opens the administrative panel. The panel contains seven main controls:

- Five links to administrative pages with editing and management functions, including **Notifications**.
- Two buttons for generating documents.

The administrative panel serves as the main navigation hub for all organizer tasks.

Every page of the admin panel shows the same header. Instead of the public navigation links, the header displays the signed-in username, and selecting the logo returns you to the admin panel root. The header offers three actions: **View site** opens the public conference website and keeps the sign-in active, **Django admin** (shown to superusers only) opens the Django administration, and **Logout** ends the sign-in on the server (see **Leave the Admin Area**).

![Admin panel overview](./assets/adminpanel.png)

The panel also shows which conference is currently being administered. Under the panel title, the conference title and its slug are displayed, for example `Conference: Workshop on Scientific Computing 2026 (wsc2026)`. All changes made from the panel affect this conference only.

## Managing Multiple Conferences

### Overview

The root address of the deployment shows a landing page with one card per conference. The cards are grouped into **Running**, **Upcoming**, and **Past** conferences, based on the conference dates set in the admin panel of the conference website. The landing page is public and requires no login.

Each conference website lives at its own address:

```
<root>/<slug>/
```

For example, with the deployment root `https://mmg-webapps.fjfi.cvut.cz/conference/`, the conference with the slug `wsc2026` is available at `https://mmg-webapps.fjfi.cvut.cz/conference/wsc2026/`.

Select a card on the landing page to open the corresponding conference website.

All data of a conference belongs to that conference: its participants, submissions, program, accommodation, hiking routes, and website texts. Nothing is shared between conferences. The admin panel opened on a conference website can only see and change the data of that conference.

Administrator accounts are global, but access is per conference. A conference-manager row grants management of one conference; a superuser can manage every conference. Sessions and cookies are not scoped per conference, and the server re-checks the grant on every request, so revoking it takes effect immediately. How accounts are created, linked, and granted access is described in **Administrator Accounts**.

### Creating a New Conference

Conferences are created in the Django administration. This is a separate interface from the admin panel described in this guide, and it requires a superuser account.

1. Open the Django administration at `<root>admin/` (for example, `https://mmg-webapps.fjfi.cvut.cz/conference/admin/`).
2. Log in with a superuser account. The Django administration has its own sign-in page, which offers the same sign-in methods as the conference admin panel (see **Access to the Administrative Interface**).
3. Select **Conferences**.
4. Select **Add Conference**.
5. Fill in the fields described below.
6. Select **Save**.

The creation form asks only for one field:

- **Slug**: the web address of the conference. The conference becomes available at `<root>/<slug>/`. The slug must be unique. The words `auth`, `admin`, `api`, `conferences`, `media`, and `static` are reserved and cannot be used.

After saving, the new conference appears on the landing page immediately and is available at its own address `<root>/<slug>/`. The conference starts empty. Organizers then open its website, enter the admin panel there, fill in its logistics (see below), and build the content as usual.

#### Conference Fields

The logistics fields of a conference are edited in the admin panel of the conference website, in **Edit Web Info** (see **Changing Conference Logistics** below), not in the Django administration:

- **Title**: the full conference name. It is shown on the landing card and in the website header. It is also used as the badges header when the badge title is empty.
- **Start date** and **End date**: shown as the date range on the landing card. They determine whether the conference is grouped as Running, Upcoming, or Past on the landing page. A conference that does not have both dates is treated as Upcoming. The year displayed with the conference is derived from the start date.
- **Location**: shown on the landing card and printed in the footer of the badges PDF.
- **Card photo**: the image shown on the landing card.
- **Hero photo**: an optional hero image for the conference.
- **Short description**: a one-line description shown on the landing card.
- **Badge title**: the header printed on the badges PDF. When this field is empty, the conference title is used instead.

### Changing Conference Logistics

The logistical facts of a conference (title, dates, location, card and hero photos, short description, badge title) are edited in the admin panel of the conference website, in **Edit Web Info**.

1. Open the conference website (`<root>/<slug>/`).
2. Enter the admin panel from the footer.
3. Open **Edit Web Info**.
4. Change the required fields in the logistics block at the top of the form.
5. Select **Save Changes**.

Website texts such as the homepage description, venue description, and footer, together with the registration settings, are edited in the same form, as described in the **Edit Website Information** chapter. Only the slug is managed in the Django administration.

### Deleting a Conference

A conference can be deleted in the Django administration only while nothing references it. Participants, abstracts, submissions, people, accommodation options, hiking routes and stops, conference days, sessions, and talks all belong to exactly one conference and are deleted together with it. The delete action is therefore offered only after every related record has been removed.

The conference settings (logistics, website texts, and the accommodation description) are part of the conference record itself, so they never block the deletion and are removed with it.

In normal operation a finished conference does not need to be deleted: once its end date has passed it moves to the **Past** group on the landing page automatically.

### Documents Are Per-Conference

Both document-generation buttons in the admin panel work on the conference you are currently administering:

- **Download Badges** produces badges from the approved submissions of the current conference. The badge header shows the conference badge title (or title), and the footer shows the conference location.
- **Download Program PDF** produces the program from the schedule of the current conference.

Generating documents on two different conferences never mixes their data.

### Old Bookmarks

The root address always shows the landing page. A bookmark to an old address such as `<root>/#/program` therefore opens the landing page instead of the expected conference page. Select the required conference card to continue.

Update bookmarks to the full conference address, for example `<root>/wsc2026/#/program`.

### Unknown Conference Addresses

An address whose conference slug matches no existing conference, for example `<root>/typo-in-the-slug/`, also shows the landing page — the conference websites are only served for real conferences. A red banner at the top of the landing page names the slug that was not found. Select the required conference card to continue, or fix the slug in the address.

## Participants Info

### Purpose

The first administrative page displays all users who completed the registration form. Its purpose is to provide a clear overview of submitted registrations in a readable format.

### Available Information

Each item displays:

- Participant information.
- Arrival and departure dates.
- Additional information provided by the participant (dietary restrictions, accessibility needs, etc.).

A stay recorded without collected dates is shown as the full conference range, and a stay whose arrival and departure dates are equal is shown as a single day.

The list is ordered alphabetically by participant surname; each full name is displayed as entered.

### Important Note

This page is not interactive. It is intended only for reading information. To modify participant data, use the **Edit Participants and Abstracts** section.

![Participants info](./assets/participantsinfo.png)

## Edit Participants and Abstracts

### Purpose

The **Edit Participants and Abstracts** section contains the complete information about participant submissions and their abstracts. This section is used for reviewing, editing, publishing, rejecting, filtering, and restoring submissions. Submissions are listed alphabetically by participant surname.

![Participant submissions](./assets/participantssubmissions.png)

### Open a Participant for Editing

1. Open **Edit Participants and Abstracts**.
2. Find the participant card.
3. Select **Edit** on the participant card.
4. Review or update the participant and abstract data, including the student flag and the participant's additional information.
5. Confirm the action in the modal window if prompted.


![Edit submission modal](./assets/editsubmissionmodal.png)

### Arrival and Departure Dates in the Admin Panel

Every submission stores its own arrival and departure dates, and all admin pages display the stored dates, never the current conference range. Stays that were recorded without collected dates (through the public form or a CSV import while the conference does not collect them) are shown as **Full conference** on the participant cards, and the edit modal shows a small read-only note that these dates were derived automatically. Overriding the dates by hand in the modal replaces the stored range and removes the derived mark.

The modal lets an organizer set the dates explicitly even while the conference does not collect them. Saving dates while the conference collects them requires a departure after the arrival; a submission with equal stored dates shows the same repair notice as the tracking page ("This submission used the full conference day; set a departure date after arrival to save changes.") and must be given a later departure before the save goes through.

Changing the participation type to **Just attend** in the modal clears the title, abstract, additional authors, and additional affiliations of the submission; the same clearing happens on the public form, the tracking link, and the CSV import.

### Publish a Submission

Publishing makes the participant and, for talks and posters, the abstract visible in the public part of the website.

Before publishing, the following fields must be filled in:

- Name
- Affiliation
- Date of arrival
- Date of departure

For a **Talk** or **Poster**, a **Title** is also required. The abstract text is optional at the form level, but it is expected for the final contribution; participants can add it later through their tracking link until submission editing closes (see the **Registration** subsection). The arrival and departure dates are stored automatically as the full conference range when the conference does not collect them.

To publish a submission:

1. Open **Edit Participants and Abstracts**.
2. Find the required submission.
3. Review the participant and abstract information.
4. Make sure all required fields are completed.
5. Select **Publish**.

### Result of Publication

After publication:

- The participant appears in the public part of the website.
- A **Talk** creates an abstract and an unpublished schedule item without an assigned presentation time.
- A **Poster** creates an abstract and an unpublished poster schedule item. Schedule it into a poster session in **Edit Program**.
- **Just attend** creates only the participant; no abstract or schedule item is created.

After publishing a talk or poster, the presentation time is still not set. To assign the time, continue to **Edit Program**.

Changing a published submission's participation type updates the public records:

- **Talk → Poster** keeps the abstract and turns the unscheduled talk into a poster item.
- **Poster → Talk** keeps the abstract and turns the poster item into a talk. If the poster was placed in a poster session, it is detached and becomes unscheduled, so schedule it again.
- **Talk or Poster → Just attend** removes the abstract and the schedule item.
- A talk that is already scheduled must be unscheduled before the submission can be changed to a poster or to just attend.

Create a **Poster session** in **Edit Program** with its own shared time slot; all posters in that session use the same slot, and the chair is optional. It is shown as a **Poster session** in the program. A session's type cannot be changed after creation; create a new session of the required type instead. Each abstract shown on the public abstracts page carries a **TO THE PROGRAM** button. Talks jump to and highlight their program row; posters jump to and highlight their poster session. The button is hidden while the program is not ready (the conference has no scheduled days yet) and appears once at least one conference day has been created.

### Edit an Already Published Submission

Published submissions can still be edited.

To find them:

1. Open the filter at the top of the page.
2. Select **Published** or **All**.
3. Find the required participant.
4. Open the record through **Edit**.
5. Save the changes.

Changes made to an already published submission are reflected immediately in the public part of the website.

### Unpublish a Submission

Published submissions have an **Unpublish** action. It removes the public Participant and Abstract, together with any scheduled program item, but keeps the submission in **Pending** state so it can be edited and published again. To reject a pending registration instead, use **Reject registration**.

Deleting a **participant** in the Django administration also unpublishes every linked submission. Those submissions stay in **Edit Participants and Abstracts** as **Pending**, while the public participant, abstract, and any linked talk — including scheduled program items — are removed. Use **Unpublish** from Edit Participants when you want to do this for one submission; use Django admin deletion when you are removing the participant record itself.

### Reject a Registration

Rejecting keeps the submission stored but removes it from the review workflow. It is intended for registrations that should not be published; it does not delete the participant data.

1. Open **Edit Participants and Abstracts**.
2. Find the required pending submission.
3. Select **Reject registration**.
4. Optionally enter a message for the participant.
5. Confirm the action.

Rejected submissions appear only under the **Rejected** tab. They are excluded from **Pending**, **Published**, and **All**, so they no longer appear in the normal review queue.

The participant can still open the tracking link and see the **Rejected** status and the optional message. Rejected submissions cannot be edited through the tracking link. Administrators can still edit them in the Django administration.

### Restore a Rejected Registration

1. Open the **Rejected** tab.
2. Find the required submission.
3. Select **Restore**.
4. Confirm the action.

The submission returns to **Pending** and the rejection message is cleared.

### Permanently Delete a Submission

Permanent deletion is available only in the Django administration. Open **Participant submissions**, select the record, and use the Django admin delete action.

Deletion is irreversible. Deleting a published submission also removes its public Participant, Abstract, and any linked talk. To keep the data but remove a registration from the review workflow, use **Reject registration** instead.

### Participant Tracking Links and Self-Service Edits

Every submission carries two identifiers that connect the participant with their registration:

- A **participant reference** in the form `<slug>-<number>`, for example `wsc2026-0042`. The number is assigned automatically and never changes.
- A **tracking link** in the form `<root>/<slug>/#/track/<token>`. The link is personal to the one submission and opens without a login.

When a participant submits the registration form, the confirmation screen shows the reference and the tracking link, together with a **Copy link** button and a warning to save the link. The link is the only way for the participant to reach their submission again, so participants are asked to keep it.

Opening the tracking link shows the participant their own submission: the reference, the current status (**Pending review**, **Published**, or **Rejected**), the submitted details, and, while submission editing is open and the submission is not rejected, an **Edit submission** button. Through this form, participants correct their own details (name, affiliation, email, abstract, photo, and, while the conference collects them, arrival and departure dates) without contacting the organizers. Editing is governed by the **Submission Editing Deadline** (see the **Registration** subsection), which is independent of the registration window: participants can keep editing after registration has closed, up to that date.

A rejected submission still shows its details, status, and the organizer's optional message, but the edit form is never available. This is enforced by the backend as well as by the hidden button.

For administrators, participant self-service edits have the following consequences:

- When a participant edits a submission that is already published, the submission automatically returns to the **Pending review** state. The public participant and abstract entries are not changed by the participant's edit; they keep the previously published data. (Edits made by administrators in **Edit Participants and Abstracts** are different; see **Edit an Already Published Submission** above.)
- The public entries are refreshed only when the submission is published again. Re-publishing also transfers the participant's edits to the public website: the public participant entry is updated to match the submission (name, affiliation, email, and photo; a photo is replaced only when the submission has one).
- Re-publishing sends the automated publication email again. This is expected behavior: every transition of a submission into the published state sends the email, including re-publication after a participant edit.

The conference end date always ends editing: once the conference has ended (or the submission-editing deadline has passed), the tracking link still shows the submission and its status, but the edit form is replaced by a notice that online editing is closed. When no submission-editing deadline is set, editing closes automatically the day before the conference start date (and stays open only if no start date is set either). This also ends adding an abstract later: once editing is closed, the abstract can no longer be added online, and the participant must contact the organizers.

The tracking page shows the stay using the dates stored on the submission. Stays that were recorded without collected dates (through the public form or a CSV import while the conference does not collect them) are derived automatically and shown as a single **Stay: Full conference** row with the stored conference date range instead of separate arrival and departure rows; submissions with explicitly stored dates keep the arrival and departure rows. While the conference does not collect the dates, the edit form hides the date fields. When the stored arrival and departure are equal, the page shows one date instead of a range.

A submission whose stored arrival and departure dates are equal (typically a legacy row recorded before the conference started collecting dates) must be repaired on its next date-bearing edit once the conference collects dates: the edit form shows a notice ("This submission used the full conference day; set a departure date after arrival to save changes."), and saving requires a departure date after the arrival. Unrelated edits made while the conference does not collect dates are not affected.

If a participant loses the tracking link, it can be recovered from the administrative interface:

1. Open **Edit Participants and Abstracts**.
2. Find the participant card. Every card shows the participant reference.
3. Select **Copy tracking link** on the card.
4. Send the copied link to the participant.

The copied address opens the participant's submission directly; no login is required on either side.

Each submission also carries a `linked_user` field, visible in the Django administration and in the API. It is an optional connection between a submission and a user account. It is not used by any current feature of the conference website; it exists as a reserved seam for possible future login-based access to submissions. It can be set only in the Django administration or through the API, never by participants themselves.

### Automatic E-mail Notifications

The website sends these automatic e-mails:

- **Registration.** When a participant completes the public registration form successfully, they receive a confirmation e-mail with their participant reference and their personal tracking link. The e-mail asks them to keep the link and not share it, because the link is the only access to their submission (see **Participant Tracking Links and Self-Service Edits** above). The message lists the arrival and departure dates only while the conference collects them; otherwise it omits them.
- **Self-service edit.** Every successful edit through the tracking page's **Edit submission** form sends a second confirmation e-mail. When the edited submission had already been published, the e-mail states that the submission has gone back to review and that the previously published version stays online until an organizer publishes the changes again.
- **Publication.** When an organizer publishes a submission, or publishes it again after a participant edit, the participant receives a publication confirmation. It is recorded as **Submission published** and follows the same delivery and retry rules as the other messages.

The short organizer copy of the registration and self-service edit events is token-free and goes to two kinds of recipients: the conference information desk when an address is configured, and any conference manager who opted in to the corresponding event in the **Notification Centre** (see below). The information desk copy goes to the **Information Desk Email** address of the conference, edited in the **Footer** subsection of **Edit Web Info** (see the **Footer Subsection** in **Edit Website Information**); a manager copy goes to the e-mail address of the manager's account. The copy carries a short summary of the submission (the reference, the participant's name and e-mail, the submission title, and, while collected, the arrival and departure dates), but it deliberately does not contain the participant's tracking link, so neither a shared mailbox nor a forwarded copy can edit submissions. Organizer copies are resolved when the event is recorded and addresses are deduplicated per organizer event, ignoring letter case: when the information desk and an enabled manager share an address, only the information desk copy is created; when two enabled managers share an address, only one copy is created, for the manager with the lower user id. Toggling a manager's preferences, changing manager grants, or changing account e-mail addresses affects future events only. When no information desk address is configured and no manager is opted in, no organizer copy is sent. The publication e-mail goes to the participant only; no organizer copy is created for it. Manual e-mails sent from the **Notification Centre** are not copied to the information desk.

Nothing else is e-mailed automatically. There are no rejection notices, no schedule-change messages, no reminders, and no digest e-mails. Rejecting a registration does not send an e-mail; the optional rejection message stays on the tracking page (see **Reject a Registration**). Organizer edits in **Edit Participants and Abstracts** and the CSV import (see **Import Pre-Registered Participants** below) never trigger these e-mails either. Conference managers can send their own plain-text e-mails from the **Notification Centre** (see below); those manual messages are composed by a person, are not copied to the information desk, and never replace these automatic messages. The publication e-mail is queued through the same mechanism and recorded as **Submission published**; every transition of a submission into the published state creates it, including re-publication after a participant edit.

Every outgoing message is recorded before it is sent, and the record survives outages. Conference managers inspect the conference's notification history and can queue a failed message again on the **History** tab of the **Notification Centre** (see **Notification Centre** below). Superusers can also inspect and re-queue the records in the Django administration:

1. Open the Django administration at `<root>admin/` (for example, `https://mmg-webapps.fjfi.cvut.cz/conference/admin/`) and sign in with a superuser account.
2. Open **Notifications**.

The list shows the creation time, the kind (submission received, submission updated, submission published, or manual message), the audience (participant or organizer), the recipient, the conference, the status, the number of send attempts, and the manager who sent a manual message (`created_by`) for each message. The list can be filtered by kind, audience, status, and conference, and searched by recipient, subject, and body. The Django administration list is read-only for inspection: messages cannot be composed or edited there, and manual messages are composed in the **Notification Centre**. Superusers can also inspect manager notification preferences under **Notification preferences**; those rows are read-only there and are changed only by each manager in the **Notification Centre**.

A message that was never delivered can be queued again. Select its row and use the **Queue pending or failed notifications for delivery** action, or use the **Resend** button for the message on the **Notification Centre** **History** tab. The action re-queues only rows with status **Pending** or **Failed** and reports how many were queued; in the default (`outbox`) mode the drain process sends them on its next pass.

The status of a message means:

| Status | Meaning |
| ------ | ------- |
| **Pending** | The message is stored and waits for the next delivery run. |
| **Sending** | The drain is sending it and holds a two-minute lease. If the process dies, the next pass returns the message to **Retrying** automatically. |
| **Retrying** | A delivery attempt failed; the next attempt is scheduled (after 60 seconds, then 120 seconds). |
| **Sent** | Delivered successfully. |
| **Failed** | Sending was given up after three attempts. The message can be re-queued. |
| **Skipped** | The message has no recipient address, so nothing was sent. |

Re-queuing keeps the message's attempt count: the action grants one further delivery attempt, and if that attempt fails the message returns to **Failed** immediately instead of starting a fresh three-attempt cycle. Fix the cause first, then re-queue again if needed. The **Resend** button in the **Notification Centre** **History** tab behaves the same way.

When a participant reports that a confirmation e-mail never arrived:

1. Open the **Notification Centre** in the conference admin panel, switch to **History**, and find the message by the participant's e-mail address; superusers can alternatively open the Django administration and find the row in **Notifications**.
2. Check **Status**, **Attempts**, and **Last error** on the row (open the message detail on the **History** tab to see **Last error**).
3. When the status is **Pending** or **Failed**, queue the message again with the **Resend** button (or the Django administration re-queue action), or ask the server operator to run, in the backend container, the command `python manage.py send_pending_notifications`. Its useful flags are `--dry-run` (report what is due without sending), `--limit` (send at most the given number of messages), and `--max-seconds` (stop the pass early).
4. Rows that stay **Sending** or **Retrying** need no manual intervention: a **Sending** row whose lease expired is returned to **Retrying** by the next delivery run, and a **Retrying** row is attempted again when its scheduled time arrives. Never run the command and the re-queue action at the same time for the same rows.
5. When the status stays **Failed** after a re-queue, or when many rows are **Failed** at once, the mail server or the configured sender address (`DEFAULT_FROM_EMAIL`) is misconfigured. This is a deployment problem that the admin panel cannot fix; see the deployment guide. Nothing is lost meanwhile: the messages stay stored and can be re-queued once mail works again.

> **Note:** Publication e-mails are queued like the other notifications. Publishing therefore succeeds even when the mail server is unavailable; the **Submission published** row is retried, and can be re-queued from **Notifications** or from the **Notification Centre** **History** tab if it ends **Failed**. In production this means the participant may receive the publication confirmation after a short delay.

### Import Pre-Registered Participants

Participants who were collected before registration opened (for example an early-bird list kept by e-mail) can be added in bulk from a CSV file. The import creates a **pending** submission for each row, exactly as if the participant had filled in the registration form themselves; nothing is e-mailed to anybody. The import does not check the registration window, so it can be run before registration opens and after it has closed.

The import lives in the **Django administration**, not in the conference website: open **Participant submissions** and select **Import CSV** in the top-right corner.

A CSV column is matched to a participant field automatically when its name matches the field name, ignoring capital letters and spaces. For example, a column called `Name` fills the participant name, `Email` the e-mail, `Abstract Title` (or `abstract_title`) the title, and `Admin Notes` the internal admin notes. The available fields are the participant-submission fields: name, e-mail, affiliation, title, abstract, contribution type, additional authors, additional affiliations, arrival and departure dates, admin notes, additional info, and the student flag; the two date columns are offered only while the conference collects the dates (see below). **Name**, **Email**, and **Affiliation** are always required, and the arrival and departure dates are required as well while the conference collects them; everything else is optional. The import applies the same validation rules as the public registration form: the affiliation must be at least 3 characters long, the abstract must not exceed 250 words, the contribution type must be allowed by the conference's **Allowed Contribution Types** setting, and a **Title** is required for Talk and Poster rows. The contribution type accepts `Talk`, `Poster`, or `Just attend` (also the Czech `přednáška` and `účast`); when the column is absent or empty, it defaults to the first allowed type, which is Talk whenever talks are allowed. Rows with `Just attend` have their title, abstract, additional authors, and additional affiliations cleared. The student flag accepts `yes`/`no` (also `true`/`false`, `y`/`n`, `1`/`0`, and `ano`/`ne`); an empty cell is treated as `no`, and any other value is an error. A `photo` column is ignored, because photos are added later.

Columns that do not match a field name are shown on the preview screen, where each can be mapped to a field by hand — for example, mapping a column called `Topic / Title (Tentative, for all now)` to **Title**. Several columns can be mapped to **Admin notes**; their values are merged, one per line (empty cells are dropped). Every other field accepts a single column.

The file may be comma-, semicolon-, or tab-separated, and may be UTF-8 or Windows-1250 encoded (the encoding Excel commonly produces for Czech text). The file must be at most 2 MB and contain at most 10,000 data rows.

To import:

1. Open **Participant submissions** in the Django administration.
2. Select **Import CSV**.
3. Choose the conference for which the participants are being imported.
4. Choose the CSV file and select **Preview**.
5. Under **Map columns**, map any unmatched column to a field, then select **Update preview** to see the effect. Repeat until the mapping is right.
6. Review the table. Each row is shown with its mapped values and a status:
   - **ok** — the row will be imported.
   - **warning** — the row is a duplicate and will be skipped.
   - **error** — the row is missing a required value or is otherwise invalid, and will be skipped.
7. Select **Confirm import**.

Nothing is saved until **Confirm import** is pressed; **Preview** and **Update preview** only display what will happen.

A row is treated as a duplicate, and skipped, when its e-mail address already appears earlier in the same file or already exists in the selected conference (as a submission or as a published participant). Because of this, the import can be run again safely: already-imported rows are skipped instead of duplicated.

Arrival and departure dates follow the conference's **Collect arrival and departure dates** setting (see the **Registration** subsection). While the conference collects them, the arrival-date and departure-date columns must be mapped and filled: a mapped date cell must use the `YYYY-MM-DD` format, an empty or invalid cell is a row error, and the values never fall back to the conference dates. While the conference does not collect them, the date columns are not offered for mapping and any date values in the file are ignored; every imported submission then stores the full conference date range as its stay, so both conference dates must be set.

Imported submissions are **pending**, so they are not visible on the public website yet. Each one already carries its tracking link, so the personal links can be distributed to the participants right away (see **Participant Tracking Links and Self-Service Edits** above). When the time comes to show the participants and their tentative titles publicly, select the imported submissions in **Edit Participants and Abstracts** and use **Publish selected submissions**.

## Notification Centre

### Overview

The **Notification Centre** is the conference admin panel's page for e-mail notifications. Open it from the **Notifications** card in the admin panel, or from the **Email participant** action on a submission card in **Edit Participants and Abstracts** (this opens the **Send email** tab with that submission preselected). The page belongs to the conference whose website it was opened from, so managers of one conference never see or change the notifications of another conference.

The page has three tabs: **Settings**, **Send email**, and **History**. The Notification Centre is available to conference managers and superusers; it does not require the Django administration.

### Settings

The **Settings** tab shows the conference's **Global Information Desk** address read-only and the signed-in manager's own notification preferences.

- **Global Information Desk** — the address that receives token-free organizer copies of registration and self-service edit events. It is displayed here for reference only and cannot be edited on this page; use **Edit in Edit Web Info → Footer** (or open **Edit Web Info** and its **Footer** subsection) to change the **Information Desk Email** address. When no address is configured, the tab says so.
- **Account e-mail** — organizer copies are sent to the e-mail address of the signed-in manager's account. When the account has no e-mail address, the page warns that notifications cannot be enabled until an e-mail is set on the account; the enabling checkboxes stay disabled, and both preferences can remain off.
- **New submission received** and **Participant updated submission** — the two automatic organizer events a manager can subscribe to. Both are off by default. Select the required events and select **Save**.

The preferences are personal to the signed-in manager and conference. They are not access grants: enabling them never gives access to a conference, and revoking a manager grant stops future copies even if the preference rows remain stored. Organizer copies never contain the participant's tracking link. Changes take effect for future events only: messages already recorded for delivery keep the recipients decided when they were created.

### Send email

The **Send email** tab composes a plain-text e-mail to selected participants. Recipients are always the e-mail addresses stored on the selected submissions of the current conference; there is no free-text recipient field, no CC or BCC, and no attachment support.

1. Select recipients in the picker. The picker lists pending, published, and rejected submissions and offers a search box (name, e-mail, participant reference) and a status filter (**All**, **Pending**, **Published**, **Rejected**). Use the checkboxes to select one or more participants, or **select all shown** to select every currently visible row. Rows without an e-mail address cannot be selected. The selected count shows how many messages will be recorded; selecting two submissions with the same e-mail address creates two messages, each with its own tracking link.
2. Enter a **Subject** and a **Body**. Both are plain text, not HTML, and accept placeholders in the form `{{ token }}`. Available tokens are `{{ name }}`, `{{ email }}`, `{{ affiliation }}`, `{{ reference }}`, `{{ tracking_link }}`, `{{ conference_title }}`, `{{ abstract_title }}`, `{{ arrival_date }}`, and `{{ departure_date }}`. The `{{ tracking_link }}` token is allowed in the body only, not in the subject; it is the recipient's personal tracking link, so keep the message private. The arrival and departure date tokens render as `YYYY-MM-DD` only while the conference collects participant dates; otherwise they render as empty text. Unknown, malformed, or expression-like placeholders are rejected rather than left in the message.
3. Optionally load a preset with **Resend tracking link** or **Registration reminder**. A preset fills the subject and body with an editable plain-text template; you can change it freely before sending. The placeholder buttons insert a token into the focused subject or body field (the subject palette omits `{{ tracking_link }}`).
4. Select **Preview** to render the message for the first selected participant. The preview uses the same renderer as the real send and shows the recipient, subject, and body without recording or sending anything.
5. Select **Send**. Confirm the dialog, which states how many messages will be recorded for delivery. The send is recorded as a batch: each selected submission gets one **Manual message** row addressed to its stored e-mail address, and every recipient gets a message rendered with their own values. Repeated attempts of the same send do not create duplicate messages; changing the recipients or the message starts a new send.

The response means the messages were recorded for delivery, not that they were delivered. In the default `outbox` mode they wait for the delivery process and appear as **Pending**; in `inline` mode the batch is attempted after the database transaction commits, inside the request, so the status may already change to **Sent**, **Retrying**, or **Failed** when the send finishes. A failure is recorded on the message (see **History**) and never discards the send. Limits: at most 500 submissions per send, a single-line subject up to 200 characters (rendered), and a body up to 50,000 characters. Manual messages are sent to the selected participants only and are never copied to the information desk.

### History

The **History** tab shows the conference's recorded notifications, newest first: automatic participant and organizer messages and manual messages. It shows the most recent 100 messages by default, and at most 500 (a capped list, not a paginated one). Use the filters to narrow the list by kind (**Submission received**, **Submission updated**, **Submission published**, **Manual message**) and status (**Pending**, **Sending**, **Retrying**, **Sent**, **Failed**, **Skipped**).

Each row shows the creation time, kind, audience, recipient, subject, status, number of attempts, submission reference, and the manager who sent a manual message (a dash for automatic messages). The list does not load message bodies. Select a row to open its detail, which shows the full rendered **Body** as plain text and the **Last error** of a failed attempt. History detail can contain a participant's personal tracking link in the body of a manual message; treat it as confidential and manager-only.

A **Resend** button is offered only for messages whose status is **Pending** or **Failed**. It asks for confirmation and then queues the message again using the same rules as the Django administration re-queue action: it clears any stale lease, schedules the next attempt immediately, and keeps the original attempt count, last error, sent time, and sender. A message that already failed three times therefore gets one further attempt; if that attempt fails again, it returns to **Failed** immediately instead of starting a new three-attempt cycle. Messages that are **Sending**, **Retrying**, **Sent**, or **Skipped** cannot be resent. In `outbox` mode a resent message becomes **Pending** until the delivery process sends it; in `inline` mode the send is attempted immediately after the request commits, so the detail may already show a new status. History itself is read-only: messages cannot be edited, and new manual messages are composed in **Send email**.

## Edit Program

### Overview

The **Edit Program** section contains two main parts:

- **Unscheduled Talks**
- **Conference Schedule**

This section is used to create conference days, create chairs, assign talks to the schedule, add breaks, and modify already scheduled items. The explanatory text shown on the public program page is edited here as well; see **Edit the Program Page Text** below.

### Unscheduled Talks Section

The **Unscheduled Talks** section displays published submissions whose presentation time has not yet been assigned.

The **Move to Unscheduled** action moves a talk from the schedule back to the **Unscheduled Talks** section. The talk becomes invisible in the public part of the website until it is assigned again.

![Unscheduled talks](./assets/unscheduledtalks.png)

### Assign a Talk to the Schedule

1. Open **Edit Program**.
2. In **Unscheduled Talks**, find the talk that should be scheduled.
3. Select **Add to Schedule**.
4. Select the conference day.
5. Select the chair.
6. Enter the start time.
7. Enter the end time.
8. Select **Save**.

### If the Required Day Does Not Exist

If the needed conference day is missing, create it first in the **Conference Schedule** section using **Add Day**.

### If the Required Chair Does Not Exist

If the needed chair is missing:

1. Verify that the correct conference day is selected.
2. If the correct day is selected and the chair is still missing, create a new chair in the **Conference Schedule** section.

### Conference Schedule Section

The **Conference Schedule** section displays the conference days as separate cards. Each card contains the talks, breaks, and chairs assigned to that day.

![Conference schedule](./assets/schedule.png)

### Add a New Conference Day

1. Open **Edit Program**.
2. In **Conference Schedule**, select **Add Day**.
3. Choose the required date.
4. Select **Save**.

A conference day can be deleted using the cross icon in the upper right corner of the corresponding day card.

### Warning

Before deleting a conference day, make sure that all talks are moved to **Unscheduled Talks**. Otherwise, the talks assigned to that day may be deleted together with it.

### Add a New Chair

1. Find the card of the required conference day.
2. Select **Add Chair** at the bottom of the card.
3. Enter the chair name.
4. Select **Save**.

### Important Note About Chairs

A newly created chair appears in the actual schedule only after at least one talk is assigned to that chair, or after a previously scheduled talk is changed to that chair.

The chair time is calculated automatically from the times of the talks assigned to that chair.

### Edit or Delete a Chair

1. Find the required chair.
2. Select the icon on the right side of the chair.
3. Edit the chair name or delete the chair.

### Result of Chair Deletion

If a chair is deleted, all talks assigned to that chair remain in the system, but they become talks without a chair. They are not deleted and remain visible in the public part of the website.

### Move a Chair to Another Day

To move a chair to another day:

1. Delete the chair from the current day.
2. Create the chair again in the required day.

The talks assigned to that chair are not moved together with the chair. After deletion, they become talks without a chair.

### Add and Edit Breaks

#### Add a Break

A break is used for schedule items that do not have a speaker and are not related to abstracts.

1. Open **Edit Program**.
2. Select **Add Break**.
3. Enter the start time.
4. Enter the end time.
5. Select **Save**.

![Add chair and break](./assets/addbreakaddchair.png)

#### Edit a Talk or Break

To change the time or chair of any talk or break:

1. Find the required talk or break.
2. Select the pen icon on the right side.
3. Update the required values.
4. Save the changes.

![Edit talk and chair](./assets/edittalkeditchair.png)

### Important Note About Moving a Talk

To move a talk to another day, select **Move to Unscheduled**. The talk is then moved to the **Unscheduled Talks** section and becomes invisible in the public part of the website. From there, assign it again to the required day, time, and chair.

### Edit the Program Page Text

The public program page shows a short explanatory text above the schedule. It is edited from the program editor.

1. Open **Edit Program**.
2. In the **Conference Schedule** section, select **Edit Page Text** next to **Add Day**.
3. Change the **Program Page Text**. Markdown formatting is supported (headings, lists, emphasis, links).
4. Select **SAVE CHANGES**.

## Edit Website Information

### Overview

The **Edit Web Info** section is used to update the content displayed in the public part of the application. It is divided into subsections corresponding to the user-facing parts of the website.

### Home Subsection

Use the **Home** subsection to update the description displayed on the homepage of the conference.

1. Open **Edit Web Info**.
2. Open the **Home** subsection.
3. Change the description in the input field.
4. Select **Save Changes**.

After saving, the updated description is displayed in the public part of the website.

The conference title, dates, location, badge title, and card and hero photos are edited in the logistics block at the top of the same form; see **Changing Conference Logistics** in **Managing Multiple Conferences**.

![Home subsection](./assets/edithome.png)

### People Card

The **People** card allows you to manage the people shown on the public website as organisers and as members of the organising committee. Each conference keeps its own list of people, and every person is stored as a single record with one or more roles. The roles are chosen with the **Organiser** and **Organising Committee** checkboxes, so the same person can hold both roles without being entered twice.

If a person has a public email address, it is shown on the website as a `mailto:` link.

Available actions:

- Change a photo using **Change Photo**.
- Add a new person using **Add Person** at the bottom of the card.
- Delete a person using the cross icon on the right side of the required record.

After making changes, select **Save** at the bottom of the card. The changes are not applied until the card is saved.

A person record can optionally be linked to an existing user account. This link is set in the Django administration, not in this editor; it is reference-only, and the person's name and email stay editable in the **People** card.

![People section](./assets/editorganizers.png)

### Optional Photo Cropping

Wherever a photo is picked — in the registration form, in the tracking link's **Edit submission** form, in the admin **Edit submission** modal, and in the **People** card — the picked photo shows a preview and an optional **Reframe Photo** button.

When a submission already has a stored photo, the admin **Edit submission** modal offers **Reframe Photo** immediately. The stored image is loaded for cropping, and the cropped result is saved with the form, so there is no need to re-upload the file.

Selecting **Reframe Photo** opens a dialog with the photo. Drag the square over the photo to frame the part to keep, then select **Crop & Save** to upload the square crop, or **Keep Original** to keep the photo exactly as picked. Cropping is always optional; without it the photo is uploaded as picked.

The crop is saved as a **JPEG up to 1024 px** on its longest side. Because the photo is re-encoded, embedded metadata such as EXIF and GPS data is removed. If the crop cannot be produced, the photo is uploaded exactly as picked — which is also what choosing **Keep Original** does.

### Registration Subsection

Use the **Registration** subsection to update the registration fee note, the registration window, the allowed contribution types, and the collection of arrival and departure dates.

1. Open the **Registration** subsection.
2. Modify the relevant input fields.
3. Select **Save**.

After a successful submission, the public registration form is replaced by a confirmation screen showing the participant reference and the personal tracking link; see **Participant Tracking Links and Self-Service Edits** in **Edit Participants and Abstracts**.

**Required Registration Data** is not edited as text. The public registration page derives the list from the settings in this subsection, and the editor shows a live preview of the list as it will appear. The list always contains the name, e-mail, and affiliation. The participation type is listed only when more than one contribution type is allowed. The title and abstract are listed only when Talk and/or Poster is allowed, worded for the allowed combination (for example, "Title and abstract of your talk or poster" when both are allowed). The arrival and departure dates are listed only while the conference collects them (see below). Optional fields, such as the photo, the student flag, and the additional information, are not listed.

The registration form asks for a participation type: **Talk**, **Poster**, or **Just attend**. The first allowed type is selected by default, which is Talk whenever talks are allowed. Talk and poster submissions show the title and abstract fields; the title is required for both. The abstract is expected for the final contribution, but the form does not force it: the participant can add it later through their tracking link until the effective submission editing deadline, and the form says so under the abstract field. Once submission editing has closed, an abstract can no longer be added online; the form then tells the participant to contact the organizers instead. **Just attend** hides the contribution fields and creates no abstract or talk when published. Changing a submission to **Just attend** later, whether in the admin panel, through the tracking link, or in a CSV import, clears its title, abstract, additional authors, and additional affiliations.

**Allowed Contribution Types** controls which of the three options the form offers; at least one must stay enabled. Existing submissions keep their type if an option is later disabled.

**Collect arrival and departure dates** controls whether the registration form asks for them. When it is enabled, the form requires both dates, the departure must be after the arrival, and the date fields are pre-filled with the conference start and end dates. When it is disabled, the form hides both date fields and every registration instead stores the full conference date range as the stay. Such stays are recorded with derived provenance: badges, the tracking page, and the admin pages always print the dates stored on the submission (a single date when arrival and departure are equal), never the current conference range, so a later change of the conference dates does not silently rewrite existing stays. An organizer can still override the dates of any submission by hand in **Edit Participants and Abstracts**.

A single-day conference cannot collect participant dates: saving equal conference start and end dates is rejected while collection is enabled, and when collection is disabled both conference dates are required. Use the following order when changing the conference length:

- **Multi-day to single-day:** turn date collection off in this subsection first, then set the equal start and end dates in the **Home** subsection.
- **Single-day to multi-day:** set different start and end dates in the **Home** subsection first, then turn date collection back on here.

The registration window has two optional dates. The **Registration Opening Date** is the first day the registration form is available; before it, the public registration form is replaced by a "not open yet" notice. The **Registration Deadline** is the last day the form is available; after it, the form is replaced by a "registration closed" notice. Outside the window the backend also rejects submission attempts directly, so the form cannot be bypassed. When both dates are empty, registration is open — but a conference whose end date has passed always has closed registration, even without a deadline.

The **Submission Editing Deadline** is an independent optional date that controls how long participants can edit their own submission through the personal tracking link (see **Participant Tracking Links and Self-Service Edits** in **Edit Participants and Abstracts**). Participants can keep editing until this date even after registration has closed. The deadline must fall on or after the registration deadline and on or before the conference end date (when those dates are set), because the conference end date always ends editing — even a later deadline cannot keep editing open past the end of the conference. When the field is empty, editing closes the day before the conference starts, based on the conference start date; if no start date is set either, editing stays open.

While the current date is more than one month before the **Submission Editing Deadline** — or, when no deadline is set, more than one month before the conference start date — the public registration form labels the arrival and departure date fields as **Arrival Date (tentative)** and **Departure Date (tentative)**. Within the final month before that reference date the labels drop the "(tentative)" suffix. The labels apply only while the conference collects the dates.

### Sponsors Subsection

Use the **Sponsors** subsection to manage the sponsor list shown on the conference homepage, between the registration call-to-action and the organising committee.

The section is optional and appears automatically: when the conference has no sponsors, the public homepage shows no Sponsors heading and no empty space. Adding the first sponsor makes the section appear; deleting the last one hides it again.

Each sponsor has the following fields:

- **Logo** — optional PNG, JPEG, or SVG image shown on the homepage. Use **Change Logo** to upload or replace it.
- **Name** — the sponsor name. It is also the accessible description of the logo and is shown as plain text when no logo is uploaded.
- **Order** — the display order. The sponsor with the lowest order number is shown first, followed by the next one.
- **Website URL** — optional link opened in a new browser tab when a visitor selects the sponsor. Leave it empty for sponsors without a website.

Available actions:

- Add a sponsor using **Add Sponsor** at the bottom of the card.
- Delete a sponsor using the cross icon on the right side of the record.
- Change the order using the **Order** input.

After making changes, select **Save** at the end of the card. Text, order, and logo changes are not applied to the public website until the card is saved. Deleting a sponsor is immediate and applies even if the card has unsaved changes.

Sponsor names are always plain text. Logos are scaled to fit within a maximum height and are never cropped, so upload images with a transparent or plain background for the best result.

### Venue Subsection

Use the **Venue** subsection to update the venue description, the optional venue photo, the embedded map, and the travel guide shown below the map. The venue description and the travel guide support Markdown formatting (headings, lists, emphasis, links); both are rendered as formatted text on the public Venue page and in the editor's live preview. The travel guide field is displayed under the map on the public Venue page; leave it empty to hide that section. The venue description is independent of the footer's **Venue Text** (see **Footer Subsection**), which is a separate plain-text field. The venue photo is shown on the public Venue page between the description and the map.

1. Open the **Venue** subsection.
2. Modify the relevant input fields.
3. Select **Save**.

#### Google Maps Embed Instruction

To copy the map link from Google Maps:

1. Open Google Maps.
2. Select **Share**.
3. Select **Embed a map**.
4. Copy the `src` value from the iframe code.
5. Paste it into the appropriate field in the admin interface.

### Accommodation Subsection

Use the **Accommodation** subsection to update the description shown at the top of the accommodation page and to manage accommodation options.

#### Change the Accommodation Description

The description supports Markdown formatting (headings, lists, emphasis, links) and is rendered as formatted text at the top of the public accommodation page.

1. Edit the input field in the accommodation subsection.
2. Select **Save**.

#### Edit Accommodation Options

Each accommodation option card allows you to:

- Edit text inputs.
- Change the photo using **Change Photo**.
- Change the display order using the **Order** input.
- Delete the option using the cross icon.

The option with the lowest order number is shown first on the public website. Option descriptions support Markdown formatting (headings, lists, emphasis, links).

#### Add a New Accommodation Option

1. Select **Add Option** at the bottom of the card.
2. Fill in the required information.
3. Save the card.

After all changes, select **Save** at the end of the card.

![Accommodation section](./assets/editaccommodation.png)

### Hiking Subsection

The **Hiking** subsection is organized into routes, and each route contains several stops.

#### Edit a Route

The route's **Way Description** supports Markdown formatting (headings, lists, emphasis, links).

1. Open the required route card.
2. Change the corresponding input fields.
3. Select **Save Route**.

#### Delete a Route

1. Open the required route card.
2. Select the red **Delete Route** button in the upper right corner.

### Warning

Deleting a route also deletes all stops contained in that route.

#### Add a New Route

Select **Add Route** at the end of the page.

#### Edit Stops

Inside a route, each stop can be updated.

Available actions:

- Edit text inputs.
- Change the photo using **Change Photo**.
- Change the display order using the **Order** input.
- Delete the stop using the cross icon.
- Add a new stop using **Add Stop**.

The stop with the lowest order number is shown first. Stop descriptions support Markdown formatting (headings, lists, emphasis, links).

After making changes to stops, select **Save** at the end of the card.

![Hiking section 1](./assets/edithiking1.png)

![Hiking section 2](./assets/edithiking2.png)

### Footer Subsection

Use the **Footer** subsection to update the information shown in the footer of the website.

1. Open the **Footer** subsection.
2. Modify the required input fields.
3. Select **Save** at the end of the card.

The footer is displayed at the bottom of every public page. The footer's **Venue Text** is a separate field from the Venue page description and is shown as plain text (no Markdown); the two fields can hold different content.

### Generate Documents

The admin panel contains two document-generation buttons:

- **Download Badges**
- **Download Program PDF**

![Download badges](./assets/badges.png)

![Download program PDF](./assets/programpdf.png)

#### Download Badges

When you select **Download Badges**, the system automatically downloads participant badges in PDF format.

The badge data is generated automatically from published submissions of the conference you are currently administering. To change badge information, update the corresponding participant data in **Edit Participants and Abstracts**.

The header of the badges PDF shows the conference badge title, or the conference title when the badge title is empty. The footer shows the conference location together with the stay dates stored on each submission (a single date when the arrival and departure are equal, for example for single-day conferences). To change these values, edit the logistics in **Edit Web Info**; see **Changing Conference Logistics** in **Managing Multiple Conferences**.

#### Download Program PDF

When you select **Download Program PDF**, the system automatically downloads the conference program in PDF format.

The program PDF is generated from the currently published schedule of the conference you are currently administering. To change the exported program, update the schedule in **Edit Program**.

## Operational Recommendations

### Before Publishing a Submission

Always verify that the following fields are filled in correctly:

- Name
- Affiliation
- Participation type
- Title (for Talk and Poster)
- Arrival date
- Departure date

### Before Generating Badges

Make sure all published participant information is correct, because badge data is taken from published submissions. Also check the conference badge title and location in **Edit Web Info**, because these values are printed on every badge.

### Before Generating the Program PDF

Make sure all talks are assigned to the correct days, chairs, and times, because the exported PDF is based on the current published schedule of the conference you are administering.

## Common Situations

### A Published Participant Is Not Visible in the Program

Publication alone is not enough. After publication, the talk still has no assigned time. Open **Edit Program** and assign the talk in **Unscheduled Talks**.

A **Poster** appears in the program only after its poster schedule item is placed in a session; that session is shown as a **Poster session**. A **Just attend** participant never appears in the program and has no contribution at all.

### A Just attend Participant Is Not in the Abstracts

This is expected. Abstract and title fields are only used for Talk and Poster submissions; a just-attend participant creates no abstract row.

### The Required Chair Does Not Appear During Scheduling

First verify that the correct conference day is selected. If the day is correct and the chair is still missing, create the chair in **Conference Schedule**.

### Changes on the Public Website Are Not Visible

For content editing pages, check whether the correct **Save** or **Save Changes** button was pressed in the relevant card or subsection.

### An Old Bookmark Opens the Landing Page

The root address always shows the landing page. Select the required conference card to continue, or update the bookmark to the full conference address, for example `<root>/wsc2026/#/program`.

### The Wrong Conference Is Being Edited

The admin panel always administers the conference whose website it was opened from; the conference title and slug are shown under the admin panel title. To edit a different conference, leave the admin area, return to the landing page, and open the other conference website.

## Note

This guide covers the standard administrative workflows of the implemented conference management system. If the application is extended in the future, the guide should be updated so that it remains consistent with the current administrative interface.
