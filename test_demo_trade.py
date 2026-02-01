#!/usr/bin/env python3
"""Test placing a trade on demo account"""

import asyncio
import json
from websockets import connect
from config import DERIV_API_TOKEN, DERIV_WS_URL, DEMO_ACCOUNT

async def test_trade():
    print("Testing demo trade...")

    async with connect(DERIV_WS_URL) as ws:
        # Authorize
        await ws.send(json.dumps({"authorize": DERIV_API_TOKEN}))
        auth = await asyncio.wait_for(ws.recv(), timeout=15)
        auth_data = json.loads(auth)

        if 'error' in auth_data:
            print(f"Auth Error: {auth_data['error']['message']}")
            return

        print(f"Authorized: {auth_data['authorize']['loginid']}")

        # Check demo balance
        await ws.send(json.dumps({"balance": 1, "account": DEMO_ACCOUNT}))
        bal = await asyncio.wait_for(ws.recv(), timeout=10)
        bal_data = json.loads(bal)
        print(f"Demo Balance: ${bal_data['balance']['balance']}")

        # Try to get a proposal for demo account
        print("\nGetting proposal for V100 CALL...")
        await ws.send(json.dumps({
            "proposal": 1,
            "amount": 5,
            "basis": "stake",
            "contract_type": "CALL",
            "currency": "USD",
            "duration": 5,
            "duration_unit": "m",
            "symbol": "R_100",
            "loginid": DEMO_ACCOUNT  # Try specifying demo account
        }))

        prop = await asyncio.wait_for(ws.recv(), timeout=15)
        prop_data = json.loads(prop)

        if 'error' in prop_data:
            print(f"Proposal Error: {prop_data['error']['message']}")
            return

        if 'proposal' in prop_data:
            print(f"Proposal ID: {prop_data['proposal']['id']}")
            print(f"Payout: ${prop_data['proposal']['payout']}")
            print(f"Ask Price: ${prop_data['proposal']['ask_price']}")

            # Try to buy on demo
            print("\nBuying contract on demo...")
            await ws.send(json.dumps({
                "buy": prop_data['proposal']['id'],
                "price": 5,
                "loginid": DEMO_ACCOUNT
            }))

            buy = await asyncio.wait_for(ws.recv(), timeout=15)
            buy_data = json.loads(buy)

            if 'error' in buy_data:
                print(f"Buy Error: {buy_data['error']['message']}")
            elif 'buy' in buy_data:
                print(f"SUCCESS! Contract ID: {buy_data['buy']['contract_id']}")
                print(f"Buy Price: ${buy_data['buy']['buy_price']}")
                print(f"Balance After: ${buy_data['buy']['balance_after']}")

if __name__ == "__main__":
    asyncio.run(test_trade())
