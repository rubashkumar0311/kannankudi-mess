with open('zerodha_algo_bot/backtest_optimized.py', 'r') as f:
    content = f.read()

old = 'pe200 = float(prev["ema200"])\n                pe20 = float(prev["ema20"])\n                prsi = float(prev["rsi"])'
new = 'pe200 = float(prev["ema200"])\n                pe20 = float(prev["ema20"])\n                pe50 = float(prev["ema50"])\n                prsi = float(prev["rsi"])'

if old in content:
    content = content.replace(old, new)
    with open('zerodha_algo_bot/backtest_optimized.py', 'w') as f:
        f.write(content)
    print('Replacement successful')
else:
    print('Pattern not found')
    lines = content.split('\n')
    for i, line in enumerate(lines[538:542], start=539):
        print(f'{i}: {repr(line)}')