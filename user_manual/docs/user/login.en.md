# Signing in

There are two ways to sign in to InkScriptio, depending on how your organisation has configured it.

![Sign-in page](../assets/screenshots/login.png)

## Standard sign-in (username and password)

This method is for users whose account was created directly in the application by an administrator.

1. Go to the sign-in page.
2. Enter your **Username** and password. The administrator gives you the username; it need not be the same as your email address.
3. Click the **Sign in** button.

### First password and forgotten password

When the administrator creates your account, you receive a welcome email with a **Set your password** link. The link is valid for a limited time (3 days by default); if it expires, ask the administrator for a new one.

The sign-in page has no forgotten-password link — you cannot reset the password yourself. Contact the administrator, who will have an email with a **Reset Password** link sent to you.

## Single sign-on (SSO)

If your organisation uses an identity provider (for example Microsoft 365,
Google Workspace or Keycloak), you can sign in with a single click, without a
separate password for InkScriptio.

1. On the sign-in page, click the **Sign in with …** button (for example
   **Sign in with Microsoft**; the administrator sets the name).
2. If you are not signed in to your provider in the browser, you will be asked
   to do so.
3. After successful verification, the system automatically redirects you to
   InkScriptio.

!!! tip "First sign-in"
    If you are signing in for the first time and the administrator has allowed your access (for example your group or domain), the system creates an account for you automatically. The welcome email then contains a sign-in link instead of a password link. If you already have an account with the same email address, the administrator has to allow linking it to SSO first.

While you work, the application quietly re-checks your sign-in with the
provider about every 15 minutes. If the provider has withdrawn your access in
the meantime, you are signed out.

## Signing out

To sign out of the application, click your name in the top right corner (navigation bar) and choose **Logout**.

With SSO this signs you out of the application only; you stay signed in at the identity provider, so the next click on the SSO button signs you in without a password. On a shared computer, sign out at the provider as well.
