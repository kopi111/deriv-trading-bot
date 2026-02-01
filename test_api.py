#!/usr/bin/env python3
"""Test Deriv API connection with authentication"""

import asyncio
import json
from websockets import connect
from config import DERIV_API_TOKEN, DERIV_WS_URL

async def test_connection():
    print("=" * 60)
    print("TESTING DERIV API CONNECTION")
    print("=" * 60)

    try:
        async with connect(DERIV_WS_URL) as ws:
            # Step 1: Authorize with token
            print("\n1. Authorizing with API token...")
            auth_request = {
                "authorize": DERIV_API_TOKEN
            }
            await ws.send(json.dumps(auth_request))
            response = await asyncio.wait_for(ws.recv(), timeout=10)
            auth_data = json.loads(response)

            if 'error' in auth_data:
                print(f"   ERROR: {auth_data['error']['message']}")
                return False

            if 'authorize' in auth_data:
                auth = auth_data['authorize']
                print(f"   SUCCESS!")
                print(f"   Account: {auth.get('loginid', 'N/A')}")
                print(f"   Email: {auth.get('email', 'N/A')}")
                print(f"   Currency: {auth.get('currency', 'N/A')}")
                print(f"   Balance: {auth.get('balance', 'N/A')}")

            # Step 2: Get account balance
            print("\n2. Fetching account details...")
            balance_request = {"balance": 1, "subscribe": 0}
            await ws.send(json.dumps(balance_request))
            response = await asyncio.wait_for(ws.recv(), timeout=10)
            balance_data = json.loads(response)

            if 'balance' in balance_data:
                bal = balance_data['balance']
                print(f"   Balance: {bal.get('balance', 'N/A')} {bal.get('currency', '')}")

            # Step 3: Test fetching V75 data
            print("\n3. Testing V75 data fetch...")
            candle_request = {
                "ticks_history": "R_75",
                "adjust_start_time": 1,
                "count": 100,
                "end": "latest",
                "granularity": 300,
                "style": "candles"
            }
            await ws.send(json.dumps(candle_request))
            response = await asyncio.wait_for(ws.recv(), timeout=10)
            candle_data = json.loads(response)

            if 'candles' in candle_data:
                print(f"   SUCCESS! Received {len(candle_data['candles'])} candles")
                last = candle_data['candles'][-1]
                print(f"   Latest price: {last['close']}")
            elif 'error' in candle_data:
                print(f"   ERROR: {candle_data['error']['message']}")

            print("\n" + "=" * 60)
            print("API CONNECTION SUCCESSFUL!")
            print("=" * 60)
            return True

    except Exception as e:
        print(f"\nERROR: {e}")
        return False

if __name__ == "__main__":
    asyncio.run(test_connection())
