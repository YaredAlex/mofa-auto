#!/bin/bash

set -e

cd /var/www/flaskapp

echo "Pulling latest changes..."
git pull origin main

echo "Installing dependencies..."
./venv/bin/pip install -r requirements.txt

echo "Restarting Flask application..."
sudo systemctl restart flaskapp

echo "Checking application status..."
sudo systemctl is-active flaskapp

echo "Deployment completed successfully!"g