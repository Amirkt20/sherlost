# Signing in with Google

Google wants to know which app is asking, so every Sherlost needs its own key. Making one is free and takes about five minutes.

1. Open the [Google Auth Platform](https://console.cloud.google.com/auth/overview) and make a project, for example *Sherlost*.
2. Choose **Get started**. Fill in a name and your e-mail address. As audience choose **External**. (*Personal* sounds right, but then only you can sign in, and it cannot be changed later.)
3. Under **Clients**, choose **Create client** and then **Web application**. Add this address under **Authorised redirect URIs**, exactly as it is:

   ```
   http://localhost:8080/v1/signin/google/back
   ```

   Use the port that `start.sh` showed you, if it is not 8080. For a Sherlost on the internet, add `https://your-address/v1/signin/google/back` as well.
4. Google now shows a client ID and a client secret. Put both in the file `.env`, next to `start.sh`:

   ```
   GOOGLE_CLIENT_ID=1234567890-abc.apps.googleusercontent.com
   GOOGLE_CLIENT_SECRET=GOCSPX-...
   ```

5. Run `sh start.sh` again. **Continue with Google** is now on the sign-in page.

Everybody with a Google account can use it at once. Sherlost only asks for a name and an e-mail address, so [the limit of 100 test users does not count](https://support.google.com/cloud/answer/15549945). Google shows the web address of your app instead of its name until you ask Google to check the name.

Keep the secret out of Git. The file `.env` is already ignored.

## The account of a university or company

Sherlost speaks OpenID Connect, so any provider that does the same works: Microsoft Entra, Keycloak, or the sign-in of a university. Register `https://your-address/v1/signin/sso/back` there, and fill in:

```
SSO_NAME=Riverside University
SSO_ISSUER=https://login.riverside-university.example
SSO_CLIENT_ID=...
SSO_CLIENT_SECRET=...
```

A place can also decide that only people with certain addresses can report and claim, for example `@riverside-university.example`. That is under **Manage**. Only confirmed addresses count, whether Google, the university or our own mail confirmed them.

## How it works, and why it is safe

The app sends you to the provider and gets back a signed statement of who you are. It never sees your password. It checks the signature, the sender, the receiver, the time, and that the answer belongs to the browser that asked (`state`, `nonce` and PKCE).

When there already is an account with the same address, Google opens that account. If that address was never confirmed, somebody else may have made the account, so its password is removed first.
