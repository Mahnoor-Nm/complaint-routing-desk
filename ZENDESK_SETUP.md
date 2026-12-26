# Connecting ResolveIQ to Zendesk

This is optional. Without it, the whole app works and nothing leaves the computer.

## 1. Create the OAuth client in Zendesk

You need to be an administrator of the Zendesk account.

1. Open **Admin Center**, then **Apps and integrations > APIs > OAuth clients**.
2. Click **Add OAuth client** and fill in:
   - **Name:** `ResolveIQ`
   - **Client kind:** `Confidential`
   - **Redirect URLs:** `http://localhost:8501` (ResolveIQ does not use it)
   - **Scopes:** `tickets:read` and `tickets:write`
3. Click **Save**. Copy the **Identifier** and the **Secret**. The secret is shown only once.

Zendesk's older API tokens are not used, because accounts created since 28 July 2026
[cannot create them](https://developer.zendesk.com/documentation/authentication/oauth-migration/).

## 2. Fill in the settings file

Copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml`, open the copy in
Notepad and type the three values between the quotes: the part of your address before
`.zendesk.com`, the Identifier and the Secret.

```toml
[zendesk]
subdomain = "yourcompany"
client_id = "resolveiq"
client_secret = "paste the secret here"
```

**Keep `secrets.toml` private.** Git ignores it. Never put it in the ZIP, a chat, a
screenshot or the demo video. If the secret leaks, delete the OAuth client in Admin
Center and make a new one.

## 3. Check it

Open the **Integrations** page. It should say **Zendesk is connected**. If not, the page
says what Zendesk answered. Then analyze a sample complaint and open its ticket.

## What is sent, and when

| Complaint | When its ticket is created |
|---|---|
| Routed automatically | Straight away |
| High priority, but the department is uncertain | Straight away, marked "Department not decided". The reviewer's decision is added later as an internal note |
| Normal priority and uncertain | After a person decides in the review queue |
| Made in the customer chat | By the same rules, with the extra tag `customer_chat`. Later chat messages are not sent |
| Saved before Zendesk was connected | When a person reviews it, or by hand on the Integrations page |

A ticket holds the complaint text, department, confidence, deciding keywords, priority
and tags such as `resolveiq` and `mortgage`. Zendesk can use the tags in its own rules.
The text is an internal note and no customer name or email address is sent. Use sample
complaints, not real customers' data.

## If Zendesk cannot be reached

- The complaint is always saved in ResolveIQ first.
- Temporary problems are retried after 1, 5, 15 and 60 minutes, or after the time Zendesk
  asks for, while the app is running. After five failed tries the ticket is marked **Failed**.
- Problems that need a person, such as a wrong secret, are marked **Failed** at once.
- **Retry waiting and failed** on the Integrations page tries again straight away.
- A retry does not create a second ticket. It first looks for the ticket by its external
  ID, then repeats the same request with the same
  [idempotency key](https://developer.zendesk.com/api-reference/ticketing/introduction/#idempotency).

## Trying it without a Zendesk account

`tests/fake_zendesk.py` is a small stand-in that runs on this computer. The steps are at
the top of that file. The app labels its results **Test ticket**, because they are not
real Zendesk tickets.
