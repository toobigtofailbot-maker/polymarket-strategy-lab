"""Independent edge boundary. The accepted table ships empty: no production method is approved."""
from contextlib import contextmanager
from contextvars import ContextVar
from decimal import Decimal, localcontext
import json
from pathlib import Path

from src.execution_gateway.gateway import GatewayError
from src.live_pilot import calibration, pilot as native

PRODUCTION_METHODS = {}  # method_id -> one accepted study record; only a separately certified change adds one
ACCEPTED_KEYS = {'method_sha256', 'corpus_proof_sha256', 'acceptance_sha256', 'decision_rule_sha256',
                 'pipeline_sha256', 'min_price', 'max_price', 'min_shares', 'max_shares',
                 'valid_until_ns'}
MARKER = 'autonomous_edge'
EDGE_MARGIN_NS = 60_000_000_000  # covers the remaining native steps up to the send
_PLAN = ContextVar('qualified_plan', default=None)  # narrows one hand-off; alone it never admits anything
ROOT = Path(__file__).resolve().parents[2]
# Every module that supplies a forecast, price, fee, size or feasibility value to the one-shot pilot.
PIPELINE_FILES = (
    'src/data_layer/analytical_research/alpha_discovery.py',
    'src/data_layer/analytical_research/alpha_factory.py',
    'src/data_layer/analytical_research/alpha_factory_registry.py',
    'src/data_layer/analytical_research/nws_ndfd_history.py',
    'src/data_layer/analytical_research/qualification_data_readiness.py',
    'src/data_layer/point_in_time_market_research/__init__.py',
    'src/data_layer/point_in_time_market_research/record_store.py',
    'src/data_layer/point_in_time_market_research/records.py',
    'src/execution_feasibility/__init__.py',
    'src/execution_feasibility/evaluator.py',
    'src/execution_feasibility/public_market.py',
    'src/live_pilot/hunter_cycle.py',
    'src/live_pilot/pilot.py',
    'tools/alpha/run_alpha_hunter.py',
    'tools/alpha/run_s10_alpha_real_01.py',
    'tools/alpha/run_shadow_alpha_cycle.py',
)
# Direct imports of the two producers that can only refuse, record or authorize; they supply no such value.
SAFETY_ONLY_IMPORTS = frozenset((
    'src.execution_gateway.gate_b', 'src.execution_gateway.gateway', 'src.execution_gateway.live_canary',
    'src.execution_gateway.live_orch', 'src.execution_gateway.store', 'src.exploratory_gate_c',
    'src.live_pilot.edge_qualifier', 'src.research_runtime.hermes_controlled_runtime',
    'src.research_runtime.hermes_controlled_runtime.strategy_manager', 'src.strategy_lifecycle'))
PIPELINE_VALUES = ('schema_version', 'categories', 'order_type', 'experimental_margin_usd', 'min_order_commitment_usd',
                   'max_order_commitment_usd', 'max_hunter_age_s', 'max_hermes_assessment_age_s')


def decision_rule_sha256(rule):
    """The strategy rule without the marker, which itself names the study that measured this rule."""
    return native._digest(native._canonical({k: v for k, v in rule.items() if k != MARKER}))


def pipeline_sha256(policy):
    """Digest of the code and owner values that steer a forecast, choice and size.

    No strategy version id: an accepted strategy contains the study digest, which records this one.
    """
    return native._digest(native._canonical(dict(
        files={name: native._digest((ROOT / name).read_bytes()) for name in PIPELINE_FILES},
        values={name: policy[name] for name in PIPELINE_VALUES})))


def qualified_plan(forecasts, candidates, abstains, policy, clock_ns):
    """Every BUY candidate the native pilot lists needs its own qualified forecast; one gap refuses all."""
    from src.live_pilot.autonomous_cycle import METHODS
    now = clock_ns()
    if not candidates or 'HUNTER_EVIDENCE_STALE' in abstains:  # a row not valid yet could appear later
        raise GatewayError('CALIBRATION_NOT_VERIFIED')
    rows = {}
    for c in candidates:
        version_id = policy['strategy_version_ids'][c['category']]
        key = (version_id, c['gamma_market_id'], c['condition_id'], c['token_id'])
        found = [f for f in forecasts
                 if (f['strategy_version_id'], f['market_id'], f['condition_id'], f['token_id']) == key]
        if (key in rows or len(found) != 1 or found[0]['native_method_id'] != METHODS[c['category']]
                or qualify_candidate(found[0])['production_eligible'] is not True
                or native._decimal(found[0]['p_lower']) != c['payout_lower'] or not now < found[0]['expires_ns']):
            raise GatewayError('CALIBRATION_NOT_VERIFIED')
        rows[key] = found[0]
    return dict(rows=rows, pipeline=pipeline_sha256(policy), clock_ns=clock_ns, bound_ns=now)


@contextmanager
def bound_plan(plan):
    """Bind one proven candidate set to exactly one native hand-off."""
    token = _PLAN.set(plan)
    try:
        yield
    finally:
        _PLAN.reset(token)


def _accepted(method_id, method_sha256):
    record = PRODUCTION_METHODS.get(method_id)
    if (record is None or set(record) != ACCEPTED_KEYS or record['method_sha256'] != method_sha256
            or not 0 < native._decimal(record['min_price']) <= native._decimal(record['max_price']) < 1
            or not 0 < native._decimal(record['min_shares']) <= native._decimal(record['max_shares'])):
        raise GatewayError('CALIBRATION_NOT_VERIFIED')
    return record


def evidence_diagnosis(scratch):
    """Replay information is separate from financial admission, even when valid."""
    from src.live_pilot.provenance import verify_capture
    evidence = verify_capture(scratch)
    return dict(status='NO_TRADE', reason='CALIBRATION_NOT_VERIFIED', p_lower=None,
                production_eligible=False, evidence=evidence)


def qualify_candidate(forecast, calibration_result=None):
    """Shaped forecasts and numerical diagnostics confer no production authority."""
    from src.live_pilot.autonomous_cycle import validate_forecast
    result = dict(status='NO_TRADE', reason='CALIBRATION_NOT_VERIFIED', p_lower=None,
                  production_eligible=False, source_method=None)
    try:
        validate_forecast(forecast)
        result['source_method'] = forecast['native_method_id']
        if calibration_result is None:
            calibration_result = calibration.historical_bound([], p_point=forecast['p_point'],
                method_id=forecast['native_method_id'], method_sha256=forecast['native_method_sha256'],
                rule_sha256=forecast['resolution_rule_sha256'], horizon_s=None,
                decision_ns=forecast['evaluated_ns'], method_frozen_ns=None)
            result['reason'] = calibration_result['reason']
        # Do not trust diagnostic flags, caller hashes, model confidence, or an injected allowlist.
        if forecast['native_method_id'] not in PRODUCTION_METHODS:
            return result
        record = _accepted(forecast['native_method_id'], forecast['native_method_sha256'])
        if forecast['expires_ns'] > record['valid_until_ns']:
            raise GatewayError('CALIBRATION_NOT_VERIFIED')
        result.update(status='QUALIFIED', reason='NATIVE_EDGE_ACCEPTED', production_eligible=True)
    except Exception:
        result.update(status='NO_TRADE', production_eligible=False, reason='CALIBRATION_NOT_VERIFIED', p_lower=None)
    return result


def require_native_edge(version, intent, *, required=False):
    """Called by LIVE-ORCH in its wallet lock, never a model-supplied callback.

    Proof is acyclic: method/study -> strategy -> current intent. A BUY needs an accepted
    entry and the candidate set that the cycle proved for this one hand-off.
    """
    try:
        rule = json.loads(version.strategy_spec_json)['execution_rule']
        if MARKER not in rule:
            if required:
                raise GatewayError('EDGE_PROOF_REQUIRED')
            return
        marker = rule[MARKER]
        if type(marker) is not dict or set(marker) != {'method_id', 'method_sha256', 'corpus_proof_sha256'}:
            raise GatewayError('EDGE_PROOF_INVALID')
        calibration.sha(marker['method_sha256']); calibration.sha(marker['corpus_proof_sha256'])
        record = _accepted(marker['method_id'], marker['method_sha256'])
        price, shares = native._decimal(intent.price_limit), native._decimal(intent.requested_shares)
        if (marker['corpus_proof_sha256'] != record['corpus_proof_sha256'] or intent.side != 'BUY'
                or decision_rule_sha256(rule) != record['decision_rule_sha256']
                or not native._decimal(record['min_price']) <= price <= native._decimal(record['max_price'])
                or not native._decimal(record['min_shares']) <= shares <= native._decimal(record['max_shares'])
                or intent.information_cutoff_ns >= record['valid_until_ns']):
            raise GatewayError('CALIBRATION_NOT_VERIFIED')
        plan = _PLAN.get()
        forecast = None if plan is None else plan['rows'].get(
            (intent.strategy_version_id, intent.gamma_market_id, intent.condition_id, intent.token_id))
        if (forecast is None or plan['pipeline'] != record['pipeline_sha256']
                or forecast['native_method_id'] != marker['method_id'] or forecast['native_method_sha256'] != marker['method_sha256']):
            raise GatewayError('CALIBRATION_NOT_VERIFIED')
        now = plan['clock_ns']()  # the same clock object the gateway uses, read now
        if (not max(plan['bound_ns'], intent.information_cutoff_ns) <= now < forecast['expires_ns']
                or now + EDGE_MARGIN_NS >= record['valid_until_ns']):
            raise GatewayError('CALIBRATION_NOT_VERIFIED')
    except GatewayError:
        raise
    except Exception:
        raise GatewayError('EDGE_PROOF_INVALID') from None


def combined_loss(checkpoint, evaluation, proposed, *, activation_ledger_head):
    """Conservative lifetime loss; profits in other lifecycles cannot replenish it."""
    calibration.sha(activation_ledger_head)
    if any(type(v) is not Decimal or not v.is_finite() or v < 0
           for v in (proposed, evaluation.total_commitment)):
        raise GatewayError('EDGE_ACCOUNT_UNVERIFIED')
    if evaluation.blocking_codes:
        raise GatewayError('EDGE_ACCOUNT_UNVERIFIED')
    with localcontext() as ctx:
        ctx.prec = 80
        episodes = checkpoint['episodes']
        ids = [e['episode_id'] for e in episodes]
        if len(ids) != len(set(ids)):
            raise GatewayError('EDGE_ACCOUNT_UNVERIFIED')
        loss = Decimal(0)
        for buy in episodes:
            if buy['binding']['side'] != 'BUY' or buy['state'] not in ('CLOSED_RECONCILED', 'TERMINAL_NO_POSITION', 'CREATE_REJECTED'):
                continue
            trades = buy['reconciliation']['trades']
            cost = sum((native._decimal(t['principal_usd']) for t in trades if t['status'] == 'CONFIRMED'), Decimal(0))
            cost += _fee(buy)
            exits = [e for e in episodes if e['binding'].get('closes_episode_id') == buy['episode_id']]
            proceeds = Decimal(0)
            for sell in exits:
                if sell['binding']['side'] != 'SELL' or sell['state'] not in ('CLOSED_RECONCILED', 'TERMINAL_NO_POSITION'):
                    raise GatewayError('EDGE_ACCOUNT_UNVERIFIED')
                proceeds += sum((native._decimal(t['principal_usd']) for t in sell['reconciliation']['trades']
                                 if t['status'] == 'CONFIRMED'), Decimal(0)) - _fee(sell)
            # No verified redemption receipt exists on this base: held-to-resolution
            # proceeds remain zero, a conservative loss rather than invented profit.
            loss += max(cost-proceeds, Decimal(0))
        total = loss + evaluation.total_commitment + proposed
        if total > Decimal(10):
            raise GatewayError('EDGE_COMBINED_LOSS_LIMIT')
        return total


def _fee(episode):
    r = episode['reconciliation']
    if r['fee_state'] == 'NOT_REQUIRED':
        return Decimal(0)
    if r['fee_state'] != 'RECONCILED' or r['actual_fee_usd'] is None:
        raise GatewayError('EDGE_ACCOUNT_UNVERIFIED')
    return native._decimal(r['actual_fee_usd'])
