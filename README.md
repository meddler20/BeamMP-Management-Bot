# BeamMP Discord Bot Setup Guide

This guide will walk you through setting up the BeamMP Discord Bot on your own server. This bot allows you and your friends to manage your BeamMP server directly from Discord.

### Features
- **Server Management:** Start, stop, restart, and check the status of your server.
- **Map Management:** Change the active map with commands or an interactive menu.
- **Mod Management:** Upload, enable/disable, and get info on mods.
- **User-Friendly:** Includes typo correction for commands and names.

---

## Step 1: Create the Discord Bot

Before you can run the script, you need to register a "Bot" with Discord.

1.  **Go to the Discord Developer Portal:** https://discord.com/developers/applications
2.  Click **"New Application"**, give it a name (e.g., "(YourBeamMPServer Bot"), and click **"Create"**.
3.  Go to the **"Bot"** tab on the left.
4.  Click **"Add Bot"**, and confirm with "Yes, do it!".
5.  **Get Your Token:** Click **"Reset Token"** and copy the long string of text. **This is your bot's password. Do not share it with anyone.** You will need this in Step 3.
6.  **Enable Intents:** Scroll down to **"Privileged Gateway Intents"** and enable all three toggles:
    * `PRESENCE INTENT`
    * `SERVER MEMBERS INTENT`
    * `MESSAGE CONTENT INTENT`
7.  Click **"Save Changes"**.

---

## Step 2: Invite the Bot to Your Discord Server

1.  In the Developer Portal, go to **"OAuth2" -> "URL Generator"**.
2.  Under **Scopes**, check the boxes for `bot` and `applications.commands`.
3.  Under **Bot Permissions**, check the box for `Administrator`. This is the easiest way to ensure the bot has all the permissions it needs to function.
4.  Scroll down and **copy the generated URL**.
5.  Paste the URL into your browser, select the Discord server you want to add it to, and authorize it.

---

## Step 3: Prepare the Bot Files

1.  **Install Python:** If you don't have it, install the latest version of Python from https://www.python.org/. **Important:** During installation, make sure to check the box that says **"Add Python to PATH"**.
2.  **Create a Folder:** Create a new folder for your bot (e.g., `C:\BeamMPBot`).
3.  **Download Files:** Place all the files from this release package (`bot.py`, `config.toml`, `requirements.txt`, `run.bat`, `setup.sh`, `basegame_leveldata`) into this new folder.
4.  **Edit the Configuration:**
    * Open `config.toml` with a text editor (like Notepad).
    * Fill in all the required information:
        * `Discord_Token`: Paste the secret bot token you copied in Step 1.
        * `BeamMP_Server_Directory`: The full path to your BeamMP server folder.
        * `Admin_Role_Name`: The exact name of the role in your Discord server that should be allowed to use the bot's commands (e.g., "BeamMP Admin").
        * `Server_Address`: The public IP or domain name of your BeamMP server.

---

## Step 4: Install Dependencies

1.  Open a terminal (Command Prompt, PowerShell, or Terminal).
2.  Navigate to your bot folder using the `cd` command (e.g., `cd C:\BeamMPBot`).
3.  Run the following command to install all the necessary Python libraries:
    ```bash
    pip install -r requirements.txt
    ```

---

## Step 5: Run the Bot

You now have two options for running the bot:

#### For Windows:
Simply double-click the `run.bat` file. A terminal window will appear, and the bot will start. **You must keep this window open for the bot to stay online.**

#### For Linux (Recommended for dedicated servers):
1.  Make the setup script executable by running: `chmod +x setup.sh`
2.  Run the setup script with administrator privileges: `sudo ./setup.sh`
3.  The script will automatically configure the bot to run as a background service. It will start on its own and will automatically restart if the server reboots.

**Your bot is now running!** You can test it by typing `!help` in your Discord server.
