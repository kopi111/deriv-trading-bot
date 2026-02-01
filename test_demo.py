#!/usr/bin/env python3
"""Test demo account access"""

import asyncio
import json
from websockets import connect
from config import DERIV_API_TOKEN, DERIV_WS_URL, DEMO_ACCOUNT

async def test_demo():
    print("Testing demo account access...")

    async with connect(DERIV_WS_URL) as ws:
        # First authorize with token
        await ws.send(json.dumps({"authorize": DERIV_API_TOKEN}))
        auth = await asyncio.wait_for(ws.recv(), timeout=15)
        auth_data = json.loads(auth)

        if 'error' in auth_data:
            print(f"Error: {auth_data['error']['message']}")
            return

        current = auth_data['authorize']['loginid']
        balance = auth_data['authorize']['balance']
        is_virtual = auth_data['authorize'].get('is_virtual', 0)

        print(f"Current: {current} | Balance: ${balance} | Virtual: {is_virtual}")

        # List all accounts
        accounts = auth_data['authorize'].get('account_list', [])
        print(f"\nAll accounts:")
        for acc in accounts:
            virt = "DEMO" if acc.get('is_virtual') else "REAL"
            print(f"  {acc['loginid']} ({virt})")

        # Try to switch to demo
        if current != DEMO_ACCOUNT:
            print(f"\nSwitching to {DEMO_ACCOUNT}...")

            # On Deriv, to switch accounts you need a token for that specific account
            # Let's check if we can get balance for demo account
            await ws.send(json.dumps({
                "balance": 1,
                "account": DEMO_ACCOUNT
            }))
            bal_resp = await asyncio.wait_for(ws.recv(), timeout=10)
            bal_data = json.loads(bal_resp)
            print(f"Demo balance response: {bal_data}")

if __name__ == "__main__":
    asyncio.run(test_demo())
