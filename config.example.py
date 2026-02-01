# Deriv API Configuration
# Copy this file to config.py and add your API token

# Get your API token from: https://app.deriv.com/account/api-token
DERIV_API_TOKEN = "your_api_token_here"
DERIV_APP_ID = "1089"
DERIV_WS_URL = f"wss://ws.binaryws.com/websockets/v3?app_id={DERIV_APP_ID}"

# Account Settings
USE_DEMO = True  # Set to False for real trading (NOT RECOMMENDED)
DEMO_ACCOUNT = "your_demo_account_id"  # e.g., VRTC1234567
