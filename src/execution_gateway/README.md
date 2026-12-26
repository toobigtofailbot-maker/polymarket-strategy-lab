# Execution Gateway

The deterministic boundary through which any order would have to pass: [gateway.py](gateway.py), [live_orch.py](live_orch.py) and the durable [store.py](store.py). The contract is `docs/live_orchestration_contract.md`.

It is implemented and dormant. No live trading authority exists; that needs an entry in `docs/live_trading_authorization.md`, deterministic risk approval and the safety controls of the contract. AI, Hermes and strategy code can propose, never send. Changes are protected scope and need an approved work package.
