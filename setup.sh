#!/bin/bash

# Check for root privileges
if [ "$EUID" -ne 0 ]; then
  echo "Please run this script with sudo: sudo ./setup.sh"
  exit
fi

echo "--- BeamMP Bot Setup for Linux ---"

# Install Python and Pip if not present
echo "Checking for dependencies..."
apt-get update
apt-get install -y python3 python3-pip

# Install Python libraries
echo "Installing Python libraries..."
pip3 install -r requirements.txt

# Get the full path to the bot script
BOT_PATH=$(pwd)
BOT_SCRIPT_PATH="$BOT_PATH/bot.py"
USER=$(logname)

echo "Bot will be installed in: $BOT_PATH"
echo "It will run as user: $USER"

# Create systemd service file
echo "Creating background service..."
SERVICE_FILE="/etc/systemd/system/beammp-bot.service"

cat > $SERVICE_FILE << EOL
[Unit]
Description=BeamMP Discord Bot
After=network.target

[Service]
User=$USER
Group=$(id -gn $USER)
WorkingDirectory=$BOT_PATH
ExecStart=/usr/bin/python3 $BOT_SCRIPT_PATH
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
EOL

# Enable and start the service
echo "Enabling and starting the service..."
systemctl daemon-reload
systemctl enable beammp-bot.service
systemctl start beammp-bot.service

echo "--- Setup Complete! ---"
echo "The bot is now running in the background."
echo "You can check its status with: sudo systemctl status beammp-bot"
echo "You can view its logs with: sudo journalctl -u beammp-bot -f"
