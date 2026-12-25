# Daily Activity Report: setup guide

One link for everyone. Trainers sign in with a PIN and fill in the day. The director signs in with a password and assesses each report.
Do steps 1 to 5 once.

## 1. Create the private Google Sheet that stores the entries
1. Create a **new, blank** Google Sheet. Do not use the current report. Keep it private.
2. Copy the long code from its link, between `/d/` and `/edit`. This is your `sheet_id`.

## 2. Let the app write to that sheet
1. Open https://console.cloud.google.com and create a project.
2. Search for **Google Sheets API** and press **Enable**.
3. Go to **IAM & Admin > Service Accounts**, create a service account, and skip the optional roles.
4. Open it, then **Keys > Add key > Create new key > JSON**. A file downloads. Treat it like a password.
5. Copy the service account's email address. In your Google Sheet press **Share**, paste it, and choose **Editor**.

## 3. Put the code on GitHub
1. Create a new repository, for example `daily-report-app`.
2. Unzip the app and upload everything inside the folder, including the `.streamlit` folder. If your computer hides
   `.streamlit`, the app still works, but without its colours and with technical error details switched on.
3. **Never upload** the Excel report, the JSON key or your filled-in secrets.

## 4. Deploy on Streamlit
1. Open https://share.streamlit.io, sign in with GitHub, and create an app from the repository. Main file: `app.py`.
2. In **Advanced settings > Secrets**, paste the contents of `secrets.example.toml` with your own values:
   a long director password, the `sheet_id`, and the values from the JSON file.
   Copy `private_key` exactly as it is in the JSON file, including every `\n`.
3. Deploy. If the repository is private, open the app's **Share** settings and make the app public so trainers can open it.
   The PINs and password still protect the records.

## 5. First sign-in
1. Sign in as **Director**. If you see "Test mode", the Google Sheet is not connected: check the Secrets.
2. In **Setup**, upload the Excel report and press **Bring in this data**.
3. Rename "New Staff" to the real name, and set a different PIN of at least 6 digits for each trainer.
4. Send each trainer their own PIN privately, then share the link in the group.

## Every month
After the month's collections are complete, open **Setup > Start the ... due list**, check the amounts and save.

## Good to know
- A trainer can fill in or correct the last 7 days. **Reviewed** locks a report. **Needs changes** opens it again.
- Refreshing the page signs you out.
- The free app sleeps after 12 hours without visitors. Press the wake-up button and wait a moment.
- To change the assessment points, batch times or the 7-day limit, edit `config.py` on GitHub.
- Forgotten PIN: the director sets a new one in Setup. Do not edit or sort the storage sheet by hand while people are using the app.

## Try it on your own computer (optional)
Create `.streamlit/secrets.toml` with only `director_password = "something"`, then run
`pip install -r requirements.txt` and `streamlit run app.py`. Entries are kept in a `local_data` folder.
