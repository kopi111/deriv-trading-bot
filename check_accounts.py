#!/usr/bin/env python3
"""Check available accounts and switch to demo"""

import asyncio
import json
from websockets import connect
from config import DERIV_API_TOKEN, DERIV_WS_URL

async def check_accounts():
    async with connect(DERIV_WS_URL) as ws:
        # Authorize
        await ws.send(json.dumps({"authorize": DERIV_API_TOKEN}))
        auth = await asyncio.wait_for(ws.recv(), timeout=15)
        auth_data = json.loads(auth)

        if 'error' in auth_data:
            print(f"Error: {auth_data['error']['message']}")
            return

        print("Current Account:")
        print(f"  ID: {auth_data['authorize']['loginid']}")
        print(f"  Balance: ${auth_data['authorize']['balance']}")
        print(f"  Currency: {auth_data['authorize']['currency']}")
        print(f"  Is Virtual: {auth_data['authorize'].get('is_virtual', 0)}")

        # Get all accounts
        print("\nAll Available Accounts:")
        accounts = auth_data['authorize'].get('account_list', [])
        for acc in accounts:
            acc_type = "DEMO" if acc.get('is_virtual') else "REAL"
            print(f"  {acc['loginid']} ({acc_type}) - {acc.get('currency', 'N/A')}")

        # Check for demo account
        demo_accounts = [a for a in accounts if a.get('is_virtual')]
        if demo_accounts:
            print(f"\nDemo account found: {demo_accounts[0]['loginid']}")
            return demo_accounts[0]['loginid']
        else:
            print("\nNo demo account found. Creating one...")
            # Request virtual account
            await ws.send(json.dumps({
                "new_account_virtual": 1,
                "type": "trading",
                "client_password": "Test1234!",
                "residence": "id",
                "verification_code": "test"
            }))
            resp = await asyncio.wait_for(ws.recv(), timeout=15)
            print(json.loads(resp))

        return None

if __name__ == "__main__":
    result = asyncio.run(check_accounts())
