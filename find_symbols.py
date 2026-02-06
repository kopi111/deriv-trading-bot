#!/usr/bin/env python3
"""Find available Step Index symbols from Deriv API"""

import asyncio
import json
from websockets import connect

async def get_active_symbols():
    ws_url = "wss://ws.binaryws.com/websockets/v3?app_id=1089"

    async with connect(ws_url) as ws:
        # Get all active symbols
        await ws.send(json.dumps({"active_symbols": "brief", "product_type": "basic"}))
        response = await asyncio.wait_for(ws.recv(), timeout=30)
        data = json.loads(response)

        if 'active_symbols' in data:
            symbols = data['active_symbols']

            print("Step Index Related Symbols:")
            print("-" * 60)

            for s in symbols:
                name = s.get('display_name', '')
                symbol = s.get('symbol', '')
                market = s.get('market_display_name', '')

                if 'step' in name.lower() or 'step' in symbol.lower():
                    print(f"{symbol:20} | {name:30} | {market}")

            print("\n\nAll Volatility/Synthetic Symbols:")
            print("-" * 60)

            for s in symbols:
                name = s.get('display_name', '')
                symbol = s.get('symbol', '')
                market = s.get('market_display_name', '')

                if market == 'Synthetic Indices' or 'volatility' in name.lower():
                    print(f"{symbol:20} | {name:30} | {market}")

asyncio.run(get_active_symbols())
