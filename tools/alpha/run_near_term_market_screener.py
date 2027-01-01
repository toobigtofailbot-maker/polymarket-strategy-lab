"""Finite scratch-only market metadata/mechanics research; never trading authority."""
from __future__ import annotations

import argparse
from collections import Counter, namedtuple
from datetime import datetime, timezone
from decimal import Decimal, localcontext, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import socket
import sys
import time
import unicodedata
import urllib.error
import urllib.request
import urllib.parse

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
from src.execution_feasibility import public_market as venue  # noqa: E402
from src.live_pilot.hunter_cycle import fee_max, size_order  # noqa: E402
from tools.alpha.run_alpha_hunter import is_v2  # noqa: E402

SCHEMA = 'near-term-market-screen@2.0.0'
NS = 10**9
D = Decimal
FEE_POLICY = 'documented-fees-20261028-near-term-02'
FEE_EXPIRY = 1793750400 * NS  # 2026-11-04T00:00:00Z
FEE_RATES = dict(crypto='0.07', sports='0.05', finance='0.04', politics='0.04',
                 economics='0.05', culture='0.05', weather='0.05', mentions='0.04',
                 tech='0.04', geopolitics='0', **{'other/general': '0.05'})
CONFIG = dict(schema_version=SCHEMA, page_limit=100, page_cap=20, market_cap=10,
              book_cap=20, request_cap=64, max_body_bytes=2*1024*1024,
              socket_timeout_s=15, acquisition_budget_s=240, window_s=7200,
              book_age_s=30, fee_policy_version=FEE_POLICY)
# This profile is deliberately outside the legacy capture/verification contract.
V2_SCHEMA = 'near-term-v2-research@1.0.0'
V2_FEE_POLICY = 'documented-v2-market-fees-20261219'
V2_FEE_FROM = int(datetime(2026, 12, 19, tzinfo=timezone.utc).timestamp()) * NS
V2_FEE_EXPIRY = V2_FEE_FROM + 7 * 86400 * NS  # Local documentation review window, not a venue expiry.
# Documented rates per category; crypto and politics have subcategories with two rates.
V2_FEE_RATES = dict(sports=('0.05',), finance=('0.05',), tech=('0.05',), economics=('0.01',), culture=('0.01',),
                    weather=('0.01',), mentions=('0.01',), geopolitics=('0',), crypto=('0.01', '0.05'),
                    politics=('0.01', '0.05'), **{'other/general': ('0.05',)})
V2_CONFIG = dict(CONFIG, schema_version=V2_SCHEMA, fee_policy_version=V2_FEE_POLICY)
V2_SELECTED = 'RESEARCH_SELECTED'
V2_UNACQUIRED = 'RESEARCH_NOT_ACQUIRED'
V2_VERIFIED = 'V2_RESEARCH_VERIFIED'
# Priority pilot: books for the first eligible page prefix, never a scan of the universe.
V2_PRIORITY_SCHEMA = 'near-term-v2-priority-research@1.0.0'
V2_PRIORITY_CONFIG = dict(V2_CONFIG, schema_version=V2_PRIORITY_SCHEMA, market_cap=3, book_cap=6)
V2_PRIORITY_VERIFIED = 'V2_PRIORITY_RESEARCH_VERIFIED'
# Pipeline profile: the priority plan, but one well-formed old book refuses its market, not the run.
V2_PIPELINE_SCHEMA = 'near-term-v2-pipeline-research@1.0.0'
V2_PIPELINE_CONFIG = dict(V2_PRIORITY_CONFIG, schema_version=V2_PIPELINE_SCHEMA, request_cap=26)
V2_PIPELINE_VERIFIED = 'V2_PIPELINE_RESEARCH_VERIFIED'
STALE = 'STALE_AT_RECEIPT'
SKIPPED = 'SKIPPED_AFTER_STALE'
FEE_QUANTUM = D('0.00001')
READ_DEADLINE = 'READ_DEADLINE_EXCEEDED'
V2_GAPS = ('V2_CAPTURE_UNVERIFIED', 'SETTLEMENT_UNVERIFIED', 'EXECUTION_UNSUPPORTED')
TIME_STATES = ('MISSING', 'MALFORMED', 'DATE_ONLY', 'TIMEZONE_MISSING', 'EXPIRED',
               'FUTURE_OUTSIDE', 'IN_WINDOW')
DIMENSIONS = ('identity', 'freshness', 'status', 'tick', 'delay', 'fee', 'minimum', 'depth', 'sdk_grid')
POSSIBLE = 'MECHANICALLY_POSSIBLE_WITH_BOUNDED_ASSUMPTIONS'
MINIMUM = 'MINIMUM_UNSATISFIABLE_WITHIN_FEE_INCLUSIVE_CAP'
UNKNOWN = 'INCONCLUSIVE_MECHANICS'
FIELDS = {
    'config': tuple(CONFIG),
    'started': ('schema_version','as_of_utc','as_of_ns','started_monotonic_ns','config_sha256'),
    'request': ('schema_version','request_index','endpoint_kind','url','started_utc','started_monotonic_ns'),
    'receipt': ('schema_version','request_index','endpoint_kind','url','started_utc','received_utc',
                'started_monotonic_ns','received_monotonic_ns','status_class','body_state',
                'raw_file','raw_sha256','byte_count'),
    'manifest': ('schema_version','config_sha256','started_sha256','as_of_utc',
                 'mechanics_evaluated_ns','fee_policy_version','sources','coverage','categories','markets','tokens','summary'),
    'coverage': ('pages_requested','available','unavailable','invalid','raw_rows','unique_ids',
                 'identical_duplicates','conflicting_ids','stop_reason','external_universe_completeness',
                 'status_counts','protocol_counts','time_counts','selection_counts','book_counts','filter_counts','fee_method_counts'),
    'category': ('category_key','label','market_count','malformed_count'),
    'market': ('market_id','source_request_index','source_row_index','category_key','protocol_state',
               'status_state','time_state','end_time_utc','selection_state','reason_codes','filter_state','category_origin'),
    'token': ('market_id','token_id','outcome_index','source_request_index','state','first_reason',
              'dimension_codes','gamma_notional_min_usd','clob_min_shares','best_ask','best_ask_depth_shares',
              'gamma_tick','clob_tick','seconds_delay','book_timestamp_ns','age_ns_at_evaluation',
              'fee_rate_bound','fee_exponent','shares','principal_usd','fee_bound_usd','all_in_usd',
              'sdk_grid_state','derived_gamma_sha256','fee_method','fee_class','fee_policy_expiry_utc'),
    'summary': ('assessment','category_count','market_count','in_window_count','selected_market_count',
                'unacquired_market_count','book_count','fresh_book_count','possible_count','minimum_failure_count',
                'inconclusive_count','resolution_within_120m_confirmed_count','external_universe_completeness','claim'),
    'terminal': ('schema_version','status','error_codes','manifest_sha256','summary'),
    'index': ('operation','terminal_sha256'),
    'verify': ('schema_version','status','error_codes','manifest_sha256','verified_operation_count',
               'network_attempts','provider_dispatches'),
    'source': ('request_index','receipt_sha256','raw_sha256'),
}
# Opt-in category-stratified mode (S10-ALPHA-STRAT-01): observed tag-query lanes,
# not row-level taxonomy. v2 records above stay byte-identical.
STRAT_SCHEMA = 'near-term-market-screen@3.0.0'
LANES = (('84','Weather'),('100328','Economy'),('74','Science'),('1','Sports'))
FIELDS.update(
    strat_market=FIELDS['market']+('lane_tag_ids',),
    strat_manifest=FIELDS['manifest']+('lanes',),
    lane=('tag_id','label','pages','raw_rows','new_unique','identical_duplicates','conflicting_ids','stop_reason'))


def strat_config(days):
    require(type(days) is int and 1<=days<=30)
    return dict(CONFIG,schema_version=STRAT_SCHEMA,window_s=days*86400,tag_lanes=[list(lane) for lane in LANES])


def mode(config):
    """Return (schema, all_horizons, horizon_days) for exactly one frozen config."""
    if config==CONFIG:
        return SCHEMA,False,None
    if config==dict(CONFIG,window_s=0):
        return SCHEMA,True,None
    if config==V2_CONFIG:
        return V2_SCHEMA,False,None
    if config==V2_PRIORITY_CONFIG:
        return V2_PRIORITY_SCHEMA,False,None
    if config==V2_PIPELINE_CONFIG:
        return V2_PIPELINE_SCHEMA,False,None
    require(type(config) is dict and type(config.get('window_s')) is int)
    days=config['window_s']//86400
    require(config==strat_config(days))
    return STRAT_SCHEMA,False,days


class Refused(ValueError):
    """Internal closed refusal; exceptions are never copied into results."""


class ReadDeadlineExceeded(Refused):
    """The total request deadline was observed to pass; not a socket timeout."""


class RedirectRefused(Refused):
    """Distinguish a redirect from a deadline/shape refusal in receipts."""


def require(value):
    if not value:
        raise Refused()


def canonical(value):
    def decimal(value):
        if isinstance(value, Decimal) and value.is_finite():
            require(-64<=value.adjusted()<=64 and len(value.as_tuple().digits)<=64)
            return format(value, 'f')
        raise Refused()
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False,
                      allow_nan=False, default=decimal).encode('utf-8')


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def record(kind, **values):
    require(set(values) == set(FIELDS[kind]))
    return values


def safe(path):
    path = Path(path)
    require(path.is_absolute() and '..' not in path.parts and not path.is_relative_to(REPO))
    existing=None
    for part in (path, *path.parents):
        try:
            info = part.lstat()
        except FileNotFoundError:
            continue
        if existing is None:
            existing=part
        require(not stat.S_ISLNK(info.st_mode) and not getattr(info, 'st_file_attributes', 0) & 0x400)
    # Resolve an existing ancestor: resolving a nonexistent Windows child can
    # retain trailing-space aliases instead of canonicalizing its parent.
    require(existing is not None and not existing.resolve(strict=True).is_relative_to(REPO.resolve(strict=True)))
    return path


def read_bytes(path, limit=8*1024*1024):
    path = safe(path)
    require(path.is_file() and stat.S_ISREG(path.stat().st_mode) and path.stat().st_size <= limit)
    with path.open('rb') as stream:
        raw = stream.read(limit+1)
    require(len(raw) <= limit)
    return raw


def read_record(path):
    raw = read_bytes(path)
    # Public payloads use venue.decode_public_json. These derived records may
    # contain 2000 projected rows, so their separate bound is the frozen schema.
    def reject(_value):
        raise Refused()
    value = json.loads(raw.decode('utf-8'), object_pairs_hook=venue._no_duplicates,
                       parse_constant=reject)
    require(canonical(value)+b'\n' == raw)
    return value


def write(path, value):
    with safe(path).open('xb') as stream:
        stream.write(canonical(value)+b'\n')
        stream.flush()
        os.fsync(stream.fileno())


def utc(ns):
    seconds, nano = divmod(ns, NS)
    return datetime.fromtimestamp(seconds, timezone.utc).replace(microsecond=nano//1000).isoformat().replace('+00:00','Z')


def timestamp(value):
    require(type(value) is str and re.fullmatch(
        r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-]\d\d:\d\d)', value))
    parsed = datetime.fromisoformat(value.replace('Z','+00:00')).astimezone(timezone.utc)
    seconds = int(parsed.replace(microsecond=0).timestamp())
    return seconds*NS + parsed.microsecond*1000


def time_bucket(value, as_of, window_s=7200):
    if value is None:
        return 'MISSING', None
    if type(value) is str and re.fullmatch(r'\d{4}-\d\d-\d\d', value):
        return 'DATE_ONLY', None
    if type(value) is str and re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?', value):
        return 'TIMEZONE_MISSING', None
    try:
        end = timestamp(value)
    except (ValueError, OverflowError, OSError):
        return 'MALFORMED', None
    return ('EXPIRED' if end<=as_of else 'FUTURE_OUTSIDE' if end-as_of>window_s*NS else 'IN_WINDOW'), end


def discovery_url(offset, as_of, *, all_horizons=False):
    require(type(offset) is int and 0<=offset<=1900 and offset%100==0)
    require(type(as_of) is int and as_of>=0)
    require(type(all_horizons) is bool)
    if all_horizons:
        return 'https://gamma-api.polymarket.com/markets?'+urllib.parse.urlencode(
            (('closed','false'),('limit','100'),('offset',str(offset))))
    query=urllib.parse.urlencode((('closed','false'),('end_date_min',utc(as_of)),
        ('end_date_max',utc(as_of+7200*NS)),('limit','100'),('offset',str(offset))))
    return 'https://gamma-api.polymarket.com/markets?'+query


def strat_url(tag, offset, as_of, days):
    require(tag in dict(LANES) and type(offset) is int and 0<=offset<=1900 and offset%100==0)
    require(type(as_of) is int and as_of>=0 and type(days) is int and 1<=days<=30)
    return 'https://gamma-api.polymarket.com/markets?'+urllib.parse.urlencode((('closed','false'),
        ('active','true'),('tag_id',tag),('end_date_min',utc(as_of)),('end_date_max',utc(as_of+days*86400*NS)),
        ('order','endDate'),('ascending','true'),('limit','100'),('offset',str(offset))))


def checked_url(url, as_of=None):
    require(type(url) is str and len(url)<=512)
    if url.startswith('https://gamma-api.polymarket.com/markets?'):
        query=urllib.parse.parse_qs(urllib.parse.urlsplit(url).query,strict_parsing=True)
        if 'tag_id' in query:
            require(all(len(v)==1 for v in query.values()) and set(query)=={'closed','active','tag_id',
                'end_date_min','end_date_max','order','ascending','limit','offset'})
            begin=timestamp(query['end_date_min'][0])
            days,rest=divmod(timestamp(query['end_date_max'][0])-begin,86400*NS)
            require(rest==0 and (as_of is None or begin==as_of))
            require(url==strat_url(query['tag_id'][0],int(query['offset'][0]),begin,days))
            return url
        if set(query) == {'closed', 'limit', 'offset'}:
            require(all(len(v)==1 for v in query.values()))
            require(url == discovery_url(int(query['offset'][0]), as_of or 0, all_horizons=True))
            return url
        require(set(query)=={'closed','end_date_min','end_date_max','limit','offset'}
            and all(len(v)==1 for v in query.values()))
        begin=timestamp(query['end_date_min'][0])
        require(as_of is None or begin==as_of)
        require(url==discovery_url(int(query['offset'][0]),begin))
        return url
    match = re.fullmatch(r'https://clob\.polymarket\.com/book\?token_id=([0-9]{1,100})', url)
    require(match is not None and venue.clob_book_url(match[1]) == url)
    return url


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise RedirectRefused()


def public_read(url, timeout, maximum, *, total_deadline=False):
    """The sole real transport. Call only after separately authorized public run."""
    checked_url(url)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    request = urllib.request.Request(url, headers={'Accept':'application/json',
        'User-Agent':'polymarket-strategy-lab/S10-ALPHA-NEAR-TERM-01'})
    deadline = time.monotonic()+timeout

    def check():
        if total_deadline and time.monotonic() >= deadline:
            raise ReadDeadlineExceeded()
        require(time.monotonic() <= deadline)

    try:
        with opener.open(request, timeout=timeout) as response:
            raw = bytearray()
            while True:
                check()
                chunk = response.read1(min(65536, maximum+1-len(raw)))
                if total_deadline:
                    check()
                if not chunk:
                    break
                raw.extend(chunk)
                if len(raw)>maximum:
                    return 'OVERSIZE', None
            return 'HTTP_2XX', bytes(raw)
    except urllib.error.HTTPError as error:
        error.close()
        return ('REDIRECT_REFUSED' if 300<=error.code<400 else 'HTTP_4XX' if 400<=error.code<500 else 'HTTP_5XX'), None
    except RedirectRefused:
        return 'REDIRECT_REFUSED', None
    except ReadDeadlineExceeded:
        return READ_DEADLINE, None
    except (TimeoutError, socket.timeout):
        return 'TIMEOUT', None
    except urllib.error.URLError as error:
        return ('TIMEOUT' if isinstance(error.reason, TimeoutError) else 'TRANSPORT_UNAVAILABLE'), None
    except (OSError, ValueError):
        return 'TRANSPORT_UNAVAILABLE', None


def priority_read(url, timeout, maximum):
    return public_read(url, timeout, maximum, total_deadline=True)


def source_body(receipt, body):
    if receipt['body_state'] != 'AVAILABLE':
        return None
    value = venue.decode_public_json(body(receipt['raw_file']))
    canonical(value)  # same bounded, UTF8-encodable scalar gate as acquisition
    if receipt['endpoint_kind']=='DISCOVERY':
        require(type(value) is list and len(value)<=100 and all(type(m) is dict for m in value))
    else:
        require(type(value) is dict)
    return value


def identity(market):
    try:
        mid = market.get('id')
        if type(mid) is int:
            mid = str(mid)
        venue.validate_gamma_market_id(mid)
        venue.validate_condition_id(market.get('conditionId'))
        tokens = venue._token_ids(market.get('clobTokenIds'))
        require(len(tokens)==2 and len(set(tokens))==2)
        for token in tokens:
            venue.validate_token_id(token)
        if is_v2(market) or market.get('version')=='v2':
            return mid, tokens, 'V2'
        require(market.get('version') in (None,'ctf','v1'))
        return mid, tokens, 'CTF'
    except (ValueError, TypeError, KeyError, venue._Invalid):
        return None, [], 'UNKNOWN'


def binary_labels(outcomes):
    """Two unambiguous display labels, returned unchanged; they imply no complement."""
    if type(outcomes) is str:
        require(len(outcomes) <= 4096)
        try:
            outcomes = json.loads(outcomes)
        except RecursionError:
            raise Refused() from None
    require(type(outcomes) is list and len(outcomes) == 2)
    keys = set()
    for label in outcomes:
        # isprintable refuses controls, surrogates, invisible formats and odd spaces.
        require(type(label) is str and 0 < len(label) <= 128 and label.isprintable() and label == label.strip())
        folded = unicodedata.normalize('NFKC', unicodedata.normalize('NFKC', label).casefold())
        keys.add(' '.join(folded.split()))
    require(len(keys) == 2 and '' not in keys)
    return outcomes


def v2_priority_identity(market):
    return v2_identity(market, any_labels=True)


def v2_identity(market, *, any_labels=False):
    """Use only the documented V2 positionIds and index-aligned binary outcomes."""
    if market.get('version') != 'v2':
        return None, [], 'CTF' if market.get('version') in ('ctf', 'v1') else 'UNKNOWN'
    try:
        mid = str(market['id']) if type(market['id']) is int else market['id']
        venue.validate_gamma_market_id(mid)
        venue.validate_condition_id(market['conditionId'])
        positions = market['positionIds']
        require(type(positions) is list and len(positions) == 2 and len(set(positions)) == 2)
        for position in positions:
            venue.validate_token_id(position)
            require(0 < int(position) < 2**256 and str(int(position)) == position)
        outcomes = market['outcomes']
        if any_labels:
            binary_labels(outcomes)
            return mid, positions, 'V2'
        if type(outcomes) is str:
            outcomes = json.loads(outcomes)
        require(type(outcomes) is list and len(outcomes) == 2 and set(outcomes) == {'Yes', 'No'})
        return mid, positions, 'V2'
    except (ValueError, TypeError, KeyError, venue._Invalid):
        return None, [], 'V2'


def status(market):
    checks = [('active',True),('closed',False),('acceptingOrders',True),('enableOrderBook',True)]
    if any(type(market.get(k)) is not bool for k, v in checks):
        return 'UNKNOWN'
    return 'ACTIVE' if all(market[k] is v for k,v in checks) else 'INACTIVE'


def category(value):
    if type(value) is not str or not 0<len(value)<=128:
        return 'UNKNOWN', 'UNKNOWN', True
    key = value.casefold()
    return digest(canonical(value)), key.upper() if key in FEE_RATES else 'OPAQUE_CATEGORY', False


def lanes(receipts, body, as_of, days):
    """Replay fair lane rotation over discovery receipts; return (lane states, pages, next URL).

    The next page is the active lane with the fewest pages, ties in frozen lane order.
    A lane still active once discovery stops is finalized by the caller.
    """
    state={tag:dict(tag_id=tag,label=label,pages=0,raw_rows=0,new_unique=0,identical_duplicates=0,
                    conflicting_ids=0,stop_reason=None) for tag,label in LANES}
    hashes={tag:set() for tag in state};last={};pages=[]

    def pending():
        active=[tag for tag,_ in LANES if state[tag]['stop_reason'] is None]
        if len(pages)>=20 or not active:
            return None
        tag=min(active,key=lambda t:state[t]['pages'])
        return tag,strat_url(tag,state[tag]['pages']*100,as_of,days)

    for r in (r for r in receipts if r['endpoint_kind']=='DISCOVERY'):
        planned=pending()
        require(planned is not None and r['url']==planned[1])
        lane=state[planned[0]];lane['pages']+=1;pages.append((r,planned[0]))
        if r['body_state']!='AVAILABLE':
            lane['stop_reason']=('SOURCE_INVALID' if r['body_state'] in ('INVALID','OVERSIZE')
                else 'FILTER_CONTRACT_UNVERIFIED' if r['status_class']=='HTTP_4XX' else 'SOURCE_UNAVAILABLE')
            continue
        rows=source_body(r,body);lane['raw_rows']+=len(rows)
        page_hash=digest(canonical(rows))
        ordered=True;previous=last.get(lane['tag_id'])
        for market in rows:
            try:
                end=timestamp(market.get('endDate'))
            except (ValueError,OverflowError,OSError):
                ordered=False;break
            ordered=previous is None or previous<=end
            if not ordered:break
            previous=end
        last[lane['tag_id']]=previous
        if len(rows)==100 and page_hash in hashes[lane['tag_id']]:
            lane['stop_reason']='SORT_OR_PAGINATION_UNVERIFIED'
        elif not ordered:
            lane['stop_reason']='ORDER_UNVERIFIED'
        elif len(rows)<100:
            lane['stop_reason']='PAGE_BOUND_REACHED'
        hashes[lane['tag_id']].add(page_hash)
    planned=pending()
    return state,pages,None if planned is None else planned[1]


def catalog(receipts, body, as_of, *, all_horizons=False, days=None, research_v2=False, priority=False):
    research_v2 = research_v2 or priority
    identify = v2_priority_identity if priority else v2_identity if research_v2 else identity
    entries, seen, conflicts, page_hashes = [], {}, set(), set()
    position_owners, condition_owners = {}, {}
    pages = [r for r in receipts if r['endpoint_kind']=='DISCOVERY']
    raw_rows = duplicates = 0
    stop = 'SOURCE_UNAVAILABLE'
    window_s = 7200 if days is None else days*86400
    if days is not None:
        lane_state,lane_pages,_=lanes(receipts,body,as_of,days)
        lane_of={r['request_index']:lane_state[tag] for r,tag in lane_pages}
        member,lane_conflicts={},{tag:set() for tag in lane_state}
    for r in pages:
        lane=None if days is None else lane_of[r['request_index']]
        if r['body_state']!='AVAILABLE':
            if lane:continue  # stratified lanes stop independently
            stop = 'SOURCE_INVALID' if r['body_state'] in ('INVALID','OVERSIZE') else 'FILTER_CONTRACT_UNVERIFIED' if r['status_class']=='HTTP_4XX' else 'SOURCE_UNAVAILABLE'
            break
        rows = source_body(r, body)
        raw_rows += len(rows)
        page_hash = digest(canonical(rows))
        repeated=len(rows)==100 and page_hash in page_hashes
        page_hashes.add(page_hash)
        for ordinal, market in enumerate(rows):
            raw_mid = market.get('id')
            mid = str(raw_mid) if type(raw_mid) is int else raw_mid
            valid_id = type(mid) is str and re.fullmatch(r'[0-9]{1,32}',mid)
            key = mid if valid_id else ('invalid',r['request_index'],ordinal)
            _, tokens, protocol = identify(market)
            if research_v2:
                # Include claims from conflicting duplicates and ineligible rows.
                condition = market.get('conditionId')
                if type(condition) is str:
                    condition_owners.setdefault(condition, set()).add(key)
                claimed = market.get('positionIds')
                if type(claimed) is list and len(claimed) <= 64:
                    for position in claimed:
                        if type(position) is not str or not re.fullmatch(r'[1-9][0-9]{0,77}',position):
                            continue
                        position_owners.setdefault(position, set()).add(key)
            fingerprint = digest(canonical(market))
            if key in seen:
                if seen[key][0]==fingerprint:
                    duplicates += 1
                    if lane:lane['identical_duplicates']+=1
                else:
                    conflicts.add(key)
                    if lane:lane_conflicts[lane['tag_id']].add(key)
                if lane:member[key].add(lane['tag_id'])
                continue
            ckey, label, malformed = category(market.get('category'))
            bucket, end = time_bucket(market.get('endDate'),as_of,window_s)
            row = record('market',market_id=mid if valid_id else None,
                source_request_index=r['request_index'],source_row_index=ordinal,category_key=ckey,
                protocol_state=protocol,status_state=status(market),time_state=bucket,
                end_time_utc=None if end is None else utc(end),selection_state='INELIGIBLE',reason_codes=[],
                filter_state='MATCH' if all_horizons or bucket=='IN_WINDOW' else 'FILTER_MISMATCH' if bucket in ('EXPIRED','FUTURE_OUTSIDE') else 'UNKNOWN',
                category_origin='MISSING' if market.get('category') is None else 'MALFORMED' if malformed else 'TOP_LEVEL')
            item = (market,row,tokens,end,label,malformed)
            seen[key]=(fingerprint,item)
            entries.append(item)
            if lane:
                member[key]={lane['tag_id']};lane['new_unique']+=1
        if lane:continue
        if repeated:
            stop = 'SORT_OR_PAGINATION_UNVERIFIED'
            break
        stop = 'PAGE_BOUND_REACHED' if len(rows)<100 else 'COVERAGE_TRUNCATED' if len(pages)==20 else 'ACQUISITION_BUDGET_EXHAUSTED'
        if len(rows)<100:
            break
    if days is not None:
        for tag,lane in lane_state.items():
            lane['conflicting_ids']=len(lane_conflicts[tag])
            if lane['stop_reason'] is None:
                lane['stop_reason']='COVERAGE_TRUNCATED' if len(pages)==20 else 'ACQUISITION_BUDGET_EXHAUSTED'
        incomplete=[lane_state[t]['stop_reason'] for t,_ in LANES if lane_state[t]['stop_reason']!='PAGE_BOUND_REACHED']
        stop=incomplete[0] if incomplete else 'PAGE_BOUND_REACHED'
    for key, (_,item) in seen.items():
        market,row,tokens,end,label,malformed=item
        reasons=row['reason_codes']
        if key in conflicts: reasons.append('PAGE_CONFLICT')
        if row['market_id'] is None or row['protocol_state']=='UNKNOWN' or (research_v2 and not tokens):
            reasons.append('IDENTITY_UNKNOWN')
        if research_v2 and tokens and (any(len(position_owners[t]) != 1 for t in tokens)
                or len(condition_owners[market['conditionId']]) != 1):
            reasons.append('V2_IDENTITY_CONFLICT')
        if row['status_state']!='ACTIVE': reasons.append('STATUS_NOT_ACTIVE')
        if row['protocol_state']!=('V2' if research_v2 else 'CTF'): reasons.append('PROTOCOL_UNSUPPORTED')
        if market.get('negRisk') is not False: reasons.append('NEG_RISK_UNSUPPORTED')
        if not all_horizons and row['time_state']!='IN_WINDOW': reasons.append('TIME_UNKNOWN_OR_OUTSIDE')
        if row['filter_state']=='FILTER_MISMATCH': reasons.append('FILTER_MISMATCH')
        if not reasons: row['selection_state']=V2_UNACQUIRED if research_v2 else 'NOT_ACQUIRED'
        if days is not None:
            row['lane_tag_ids']=[tag for tag,_ in LANES if tag in member[key]]
            record('strat_market',**row)
    candidates = sorted((e for e in entries if not e[1]['reason_codes']),key=(lambda e:(e[3] if e[3] is not None and e[3]>as_of else 2**63, e[1]['market_id'])) if all_horizons else (lambda e:(e[3], int(e[1]['market_id']))) if research_v2 else (lambda e:e[3]))
    selected=candidates[:V2_PRIORITY_CONFIG['market_cap'] if priority else 10]
    if priority and selected:
        stop = 'EARLY_ELIGIBLE_PREFIX'
    for item in selected:
        item[1]['selection_state']=V2_SELECTED if research_v2 else 'SELECTED'
    coverage=dict(pages_requested=len(pages),available=sum(r['body_state']=='AVAILABLE' for r in pages),
        unavailable=sum(r['body_state']=='UNAVAILABLE' for r in pages),
        invalid=sum(r['body_state'] in ('INVALID','OVERSIZE') for r in pages),raw_rows=raw_rows,
        unique_ids=sum(type(k) is str for k in seen),identical_duplicates=duplicates,
        conflicting_ids=len(conflicts),stop_reason=stop,external_universe_completeness='UNPROVEN')
    if days is not None:
        coverage['lanes']=[record('lane',**lane_state[t]) for t,_ in LANES]  # analyze moves these to the manifest
    return entries,selected,coverage


def decimal(value, *, positive=False):
    require(type(value) in (str,int,Decimal) and len(str(value))<=64)
    result=D(value)
    require(result.is_finite() and -64<=result.adjusted()<=64
        and len(result.as_tuple().digits)<=64
        and (result>0 if positive else result>=0) and result<=D('1000000000000000'))
    return result


def economics(item, token, outcome, receipt, body, evaluated):
    market,mrow,*_=item
    row={key:None for key in FIELDS['token']}
    row.update(market_id=mrow['market_id'],token_id=token,outcome_index=outcome,
        source_request_index=None if receipt is None else receipt['request_index'],state=UNKNOWN,
        first_reason='BOOK_NOT_ACQUIRED',dimension_codes={k:'UNKNOWN' for k in DIMENSIONS},sdk_grid_state='UNKNOWN',
        fee_method='UNKNOWN',fee_class='UNKNOWN',fee_policy_expiry_utc=utc(FEE_EXPIRY))
    dimensions=row['dimension_codes']
    if receipt is None or receipt['body_state']!='AVAILABLE':
        row['first_reason']='BOOK_NOT_ACQUIRED' if receipt is None else 'BOOK_UNAVAILABLE'
        return row
    try:
        raw=source_body(receipt,body)
        require(raw.get('version') in (None,'ctf','v1'))
        snapshot=venue.build_public_venue_snapshot(gamma_market_id=mrow['market_id'],
            condition_id=market['conditionId'],token_id=token,
            acquisition_started_ns=timestamp(receipt['started_utc']),
            acquisition_completed_ns=timestamp(receipt['received_utc']),
            gamma=venue.SourceFetchResult('BODY',canonical(market)),
            clob=venue.SourceFetchResult('BODY',body(receipt['raw_file'])))
        row['derived_gamma_sha256']=digest(canonical(market))
        require(snapshot.gamma_source_state=='AVAILABLE' and snapshot.clob_source_state=='AVAILABLE')
        dimensions['identity']='PASS' if snapshot.gamma_neg_risk is False and snapshot.book_neg_risk is False else 'FAIL'
        dimensions['status']='PASS' if mrow['status_state']=='ACTIVE' else 'FAIL'
        age=evaluated-snapshot.book_timestamp_ns
        dimensions['freshness']='PASS' if 0<=age<=30*NS else 'FAIL'
        row.update(gamma_notional_min_usd=snapshot.gamma_min_order_notional_usd,
            clob_min_shares=snapshot.book_min_order_size_raw,gamma_tick=snapshot.gamma_tick_size,
            clob_tick=snapshot.book_tick_size,seconds_delay=snapshot.seconds_delay,
            book_timestamp_ns=snapshot.book_timestamp_ns,age_ns_at_evaluation=age)
        require(snapshot.asks)
        ask=min(D(p) for p,q in snapshot.asks)
        depth=sum((D(q) for p,q in snapshot.asks if D(p)==ask),D(0))
        require(0<ask<1)
        tick=decimal(snapshot.book_tick_size,positive=True)
        dimensions['tick']='PASS' if (tick in map(D,('0.1','0.01','0.005','0.0025','0.001','0.0001'))
            and snapshot.gamma_tick_size is not None and tick==D(snapshot.gamma_tick_size)
            and all(D(p)%tick==0 for p,q in (*snapshot.bids,*snapshot.asks))) else 'FAIL'
        dimensions['delay']='PASS' if snapshot.seconds_delay==0 else 'FAIL'
        row.update(best_ask=str(ask),best_ask_depth_shares=str(depth))
        gamma_min=decimal(snapshot.gamma_min_order_notional_usd,positive=True)
        book_min=decimal(snapshot.book_min_order_size_raw,positive=True)
        key=market.get('category')
        require(evaluated<FEE_EXPIRY and type(snapshot.fees_enabled) is bool
            and snapshot.fee_taker_only is True and decimal(snapshot.fee_exponent)==1)
        gamma_rate=decimal(snapshot.fee_rate)
        require(gamma_rate<=1 and (snapshot.fees_enabled or gamma_rate==0))
        # Dated upstream production-fee fixture supports only this exact fallback
        # class. A feeType suffix is not protocol evidence; zero_fees is unknown.
        if type(key) is str and key.casefold() in FEE_RATES:
            require(market.get('comboStatus') in (None,'disabled'))
            bound=D(FEE_RATES[key.casefold()])
            method='TOP_LEVEL_CATEGORY'
            fee_class='RECOGNIZED_CATEGORY'
        else:
            require(key is None and market.get('feeType')=='politics_fees'
                and market.get('version')=='v1' and market.get('comboStatus')=='disabled'
                and mrow.get('protocol_state')=='CTF')
            bound=D('0.07')
            method='DOCUMENTED_WORST_CASE_CATEGORY_UNKNOWN'
            fee_class='POLITICS_STANDARD'
        rate=max(gamma_rate if snapshot.fees_enabled else D(0),bound)
        dimensions['fee']='PASS'
        row.update(fee_rate_bound=str(rate),fee_exponent=1,fee_method=method,fee_class=fee_class)
        # Unknown dimensions dominate; a stale source never proves a current negative.
        if any(dimensions[k]!='PASS' for k in ('identity','status','freshness','tick','delay')):
            row['first_reason']='SOURCE_OR_VENUE_DIMENSION_INVALID'
            return row
        try:
            q,fee=size_order(ask=ask,depth=depth,rate=rate,exponent=1,cap=D('5'),floor=D('2'),
                            gamma_min=gamma_min,book_min=book_min,seconds_delay=snapshot.seconds_delay)
        except Exception as error:
            if getattr(error,'code',None)==MINIMUM:
                row.update(state=MINIMUM,first_reason=MINIMUM)
                dimensions['minimum']='FAIL'
            else:
                row['first_reason']='DEPTH_BELOW_SIZE'
                dimensions['depth']='FAIL'
            return row
        while q>0 and (q*ask)%D('.01'):
            q-=D('.01')
        fee=fee_max(q,ask,rate,1)
        if q*ask+fee<D('2') or q*ask<gamma_min or q<book_min:
            row.update(state=MINIMUM,first_reason=MINIMUM,sdk_grid_state='FAIL')
            dimensions['minimum']='FAIL'
            return row
        require(q>0 and q*ask+fee<=5 and depth>=q)
        dimensions.update(minimum='PASS',depth='PASS',sdk_grid='PASS')
        row.update(state=POSSIBLE,first_reason=None,sdk_grid_state='PASS',shares=str(q),
                   principal_usd=str(q*ask),fee_bound_usd=str(fee),all_in_usd=str(q*ask+fee))
    except (ValueError,TypeError,KeyError,ArithmeticError):
        row['first_reason']='FEE_UNKNOWN' if dimensions['identity']=='PASS' and dimensions['fee']=='UNKNOWN' else 'NATIVE_SOURCE_INVALID'
    return row


def counts(rows,key,states):
    observed=Counter(r[key] for r in rows)
    return {state:observed[state] for state in states}


def v2_book_facts(item, position, receipt, body, *, any_age=False):
    """Only the public book shape is shared with the legacy normalizer."""
    market, _, positions, *_ = item
    require(position in positions and receipt['url'] == venue.clob_book_url(position))
    raw = source_body(receipt, body)
    require(raw.get('version') == 'v2' and raw.get('neg_risk') is False)
    facts = venue.normalize_clob_book(raw, condition_id=market['conditionId'], token_id=position)
    tick = decimal(facts['book_tick_size'], positive=True)
    require(tick in map(D, ('0.1','0.01','0.005','0.0025','0.001','0.0001'))
            and tick == decimal(market['orderPriceMinTickSize'], positive=True)
            and all(D(p) % tick == 0 for p, _ in (*facts['bids'], *facts['asks'])))
    # Gamma minimum is USDC notional; the book minimum is shares. Never equate them.
    decimal(market['orderMinSize'], positive=True)
    decimal(facts['book_min_order_size_raw'], positive=True)
    age = timestamp(receipt['received_utc']) - facts['book_timestamp_ns']
    require(0 <= age and (any_age or age <= 30*NS))
    return facts


FeePolicy = namedtuple('FeePolicy', 'from_ns until_ns rates')
V2_BUILT_IN = FeePolicy(V2_FEE_FROM, V2_FEE_EXPIRY, {k: frozenset(map(D, v)) for k, v in V2_FEE_RATES.items()})


def v2_fee_policy(document):
    """One reviewed, dated policy document as the input of the fee functions below; a malformed or stretched one is refused."""
    from src.data_layer.analytical_research import v2_prospective_campaign as campaign  # only the reviewed-policy path needs it
    found = campaign.validate_fee_policy(document)
    return FeePolicy(timestamp(found['reviewed_at']), timestamp(found['valid_until']),
                     {k: frozenset(map(D, v)) for k, v in found['rates'].items()})


def v2_fee_exact(market, ask, acquired, evaluated, policy=V2_BUILT_IN):
    """(rate, unrounded fee per one hypothetical share) from admissible dated inputs, or None. Without a reviewed policy the
    built-in review of 2026-12-19 applies; neither one extends itself."""
    if not policy.from_ns <= acquired <= evaluated < policy.until_ns:
        return None
    try:
        schedule = venue._fee_schedule(market['feeSchedule'])
        rate = decimal(schedule['fee_rate'])
        enabled = market['feesEnabled']
        require(type(enabled) is bool and schedule['fee_taker_only'] is True
                and decimal(schedule['fee_exponent']) == 1
                and decimal(schedule['fee_rebate_rate']) <= 1
                and any(rate in rates for rates in policy.rates.values())
                and enabled == (rate > 0))
        category = market.get('category')
        if category is not None:
            require(type(category) is str and rate in policy.rates.get(category.casefold(), ()))
        exact = rate * ask * (1 - ask)
        require(exact == 0 or exact >= FEE_QUANTUM)  # sub-quantum stays unknown
        return rate, exact
    except (ValueError, TypeError, KeyError, ArithmeticError, venue._Invalid):
        return None


def v2_fee(market, ask, acquired, evaluated, policy=V2_BUILT_IN):
    """Dated official Gamma feeSchedule + taker fee formula, per one hypothetical share."""
    found = v2_fee_exact(market, ask, acquired, evaluated, policy)
    # Official docs specify five decimal places but not a midpoint rule; never assume a charge.
    if found is None or found[1] % FEE_QUANTUM == FEE_QUANTUM / 2:
        return None
    return str(found[0]), str(found[1].quantize(FEE_QUANTUM, rounding=ROUND_HALF_UP))


def v2_fee_bounds(market, ask, acquired, evaluated, policy=V2_BUILT_IN):
    """(state, rate, lower, upper) in USDC per hypothetical share; the upper end is for cost models only."""
    exact = v2_fee(market, ask, acquired, evaluated, policy)
    if exact is not None:
        return 'EXACT_MODELED', exact[0], exact[1], exact[1]
    found = v2_fee_exact(market, ask, acquired, evaluated, policy)
    if found is None:
        return 'UNKNOWN', None, None, None
    # Only a midpoint is left: the undocumented rule picks one of these two neighbours.
    return ('BOUNDED_MIDPOINT', str(found[0]), str(found[1].quantize(FEE_QUANTUM, rounding=ROUND_FLOOR)),
            str(found[1].quantize(FEE_QUANTUM, rounding=ROUND_CEILING)))


def v2_economics(item, position, outcome, receipt, body, evaluated, started, gamma_received, *, pipeline=False):
    market, mrow, *_ = item
    outcomes = market['outcomes']
    if type(outcomes) is str:
        outcomes = json.loads(outcomes)
    row = dict(market_id=mrow['market_id'], condition_id=market['conditionId'],
        position_id=position, outcome_index=outcome, outcome=outcomes[outcome],
        gamma_observed_utc=gamma_received,
        source_request_index=None if receipt is None else receipt['request_index'],
        state=UNKNOWN, first_reason='BOOK_NOT_ACQUIRED', dimension_codes={k:'UNKNOWN' for k in DIMENSIONS},
        best_bid=None, best_ask=None, spread=None, bid_depth_shares=None, ask_depth_shares=None,
        gamma_min_notional_usdc=None, book_min_shares=None, tick_size=None, book_timestamp_ns=None,
        age_ns_at_evaluation=None, fee_method='UNKNOWN', fee_rate=None, taker_fee_per_share_usdc=None,
        fee_policy_expiry_utc=utc(V2_FEE_EXPIRY), derived_gamma_sha256=digest(canonical(market)))
    if pipeline:
        row.update(fee_state='UNKNOWN', fee_lower_usdc_per_share=None, fee_upper_usdc_per_share=None)
    dimensions = row['dimension_codes']
    if receipt is None or receipt['body_state'] != 'AVAILABLE':
        if receipt is not None:
            row['first_reason'] = 'BOOK_UNAVAILABLE'
        return row
    stop = (v2_pipeline_receipt if pipeline else v2_receipt_stop)(receipt, body, started, item, position)
    if stop is not None:
        row['first_reason'] = stop
        if stop == STALE:
            # The age is evidence; prices of a refused book are not shown as observations.
            stale_ns = v2_book_facts(item, position, receipt, body, any_age=True)['book_timestamp_ns']
            row.update(book_timestamp_ns=stale_ns, age_ns_at_evaluation=evaluated-stale_ns)
            dimensions.update(identity='PASS', status='PASS', tick='PASS', freshness='FAIL')
        return row
    try:
        facts = v2_book_facts(item, position, receipt, body)
        age = evaluated - facts['book_timestamp_ns']
        row.update(book_timestamp_ns=facts['book_timestamp_ns'], age_ns_at_evaluation=age,
                   gamma_min_notional_usdc=str(decimal(market['orderMinSize'], positive=True)),
                   book_min_shares=facts['book_min_order_size_raw'], tick_size=facts['book_tick_size'])
        dimensions.update(identity='PASS', status='PASS', tick='PASS',
                          freshness='PASS' if 0 <= age <= 30*NS else 'FAIL')
        if dimensions['freshness'] != 'PASS':
            row['first_reason'] = 'BOOK_STALE_AT_EVALUATION'
            return row
        bids, asks = facts['bids'], facts['asks']
        if bids:
            row.update(best_bid=bids[0][0], bid_depth_shares=bids[0][1])
        if asks:
            row.update(best_ask=asks[0][0], ask_depth_shares=asks[0][1])
            fee = v2_fee(market, D(row['best_ask']), timestamp(gamma_received), evaluated)
            if fee is not None:
                row.update(fee_method='V2_MARKET_SCHEDULE', fee_rate=fee[0], taker_fee_per_share_usdc=fee[1])
                dimensions['fee'] = 'PASS'
            if pipeline:
                state, rate, low, high = v2_fee_bounds(market, D(row['best_ask']), timestamp(gamma_received), evaluated)
                row.update(fee_state=state, fee_lower_usdc_per_share=low, fee_upper_usdc_per_share=high)
                if state == 'BOUNDED_MIDPOINT':  # the fee dimension stays UNKNOWN: a bound is not a fee
                    row.update(fee_method='V2_MIDPOINT_BOUND', fee_rate=rate)
        if bids and asks:
            row['spread'] = str(D(row['best_ask']) - D(row['best_bid']))
            dimensions['depth'] = 'PASS'
        row.update(state='V2_L2_RESEARCH_ONLY',
                   first_reason='FEE_UNKNOWN' if dimensions['fee']=='UNKNOWN' else 'EXECUTION_UNSUPPORTED')
    except (ValueError, TypeError, KeyError, ArithmeticError, venue._Invalid):
        row['first_reason'] = 'V2_BOOK_INVALID'
    return row


def v2_receipt_stop(receipt, body, started, item=None, position=None):
    if receipt['status_class'] == READ_DEADLINE:
        return READ_DEADLINE
    if receipt['body_state'] != 'AVAILABLE':
        return 'RESPONSE_UNAVAILABLE_OR_INVALID'
    if receipt['received_monotonic_ns'] - started['started_monotonic_ns'] >= 240*NS:
        return 'ACQUISITION_EXPIRED'
    if receipt['received_monotonic_ns'] - receipt['started_monotonic_ns'] > 15*NS:
        return 'RESPONSE_TIMEOUT'
    if receipt['endpoint_kind'] == 'BOOK':
        try:
            v2_book_facts(item, position, receipt, body)
        except (ValueError, TypeError, KeyError, ArithmeticError, venue._Invalid):
            return 'V2_BOOK_INVALID'
    return None


def v2_pipeline_receipt(receipt, body, started, item, position):
    """Every hard stop first; STALE only when age is the sole failing rule of a book."""
    stop = v2_receipt_stop(receipt, body, started, item, position)
    if stop == 'V2_BOOK_INVALID':
        try:
            v2_book_facts(item, position, receipt, body, any_age=True)
            return STALE
        except (ValueError, TypeError, KeyError, ArithmeticError, venue._Invalid):
            pass
    return stop


def v2_pipeline_books(selected, books, body, started):
    """The one book decision shared by run and replay, re-derived from the receipts so far.

    Returns (next (item, position) or None, hard stop or None, {position: receipt}, skipped positions)."""
    waiting, bound, skipped = iter(books), {}, []
    for item in selected:
        positions = sorted(item[2], key=int)
        for index, position in enumerate(positions, 1):
            receipt = next(waiting, None)
            if receipt is None:
                return (item, position), None, bound, skipped
            require(receipt['url'] == venue.clob_book_url(position))
            bound[position] = receipt
            stop = v2_pipeline_receipt(receipt, body, started, item, position)
            if stop == STALE:
                skipped += positions[index:]
                break
            if stop is not None:
                require(next(waiting, None) is None)
                return None, stop, bound, skipped
    require(next(waiting, None) is None)
    return None, None, bound, skipped


def v2_priority_step(pages, page_hashes, body, started):
    """The one page decision shared by run and replay: (stop reason, pagination done, frozen selection)."""
    stop = v2_receipt_stop(pages[-1], body, started)
    if stop is not None:
        return stop, True, []
    page = source_body(pages[-1], body)
    fingerprint = digest(canonical(page))
    if len(page)==100 and fingerprint in page_hashes:
        return 'SORT_OR_PAGINATION_UNVERIFIED', True, []
    page_hashes.add(fingerprint)
    # Conflicts only ever remove rows, so a newly eligible market must come from the new page.
    selected = catalog(pages[-1:], body, started['as_of_ns'], priority=True)[1]
    if selected and len(pages) > 1:
        selected = catalog(pages, body, started['as_of_ns'], priority=True)[1]
    return None, bool(selected) or len(page)<100 or len(pages)==V2_PRIORITY_CONFIG['page_cap'], selected


def v2_pair_counts(tokens):
    """Pair denominators at the one evaluation instant; tokens hold two rows per market."""
    valid = lambda t: t['state']=='V2_L2_RESEARCH_ONLY'
    passed = lambda t, key: valid(t) and t['dimension_codes'][key]=='PASS'
    pairs = list(zip(tokens[::2], tokens[1::2]))
    both = [p for p in pairs if all(map(valid, p))]
    two_sided = [p for p in both if all(passed(t,'depth') and passed(t,'freshness') for t in p)]
    return dict(planned_pairs=len(pairs), fresh_two_sided_pairs=len(two_sided),
        fee_complete_pairs=sum(all(passed(t,'fee') for t in p) for p in two_sided),
        empty_or_one_sided_pairs=len(both)-len(two_sided),
        partial_pairs=sum(valid(a) != valid(b) for a,b in pairs),
        unobserved_pairs=sum(not valid(a) and not valid(b) for a,b in pairs),
        valid_fresh_books=sum(map(valid, tokens)),
        unusable_books=sum(t['source_request_index'] is not None and not valid(t) for t in tokens),
        not_acquired_books=sum(t['source_request_index'] is None for t in tokens))


def v2_pipeline_counts(tokens, skipped):
    """The priority counts, with every planned book in exactly one of six disjoint groups."""
    reasons = Counter(t['first_reason'] for t in tokens)
    counts_ = v2_pair_counts(tokens)
    old = reasons[STALE], reasons['BOOK_STALE_AT_EVALUATION']
    pairs = list(zip(tokens[::2], tokens[1::2]))
    known = [p for p in pairs if all(t['dimension_codes']['depth'] == 'PASS' and t['fee_state'] != 'UNKNOWN' for t in p)]
    counts_.update(stale_at_receipt_books=old[0], stale_at_evaluation_books=old[1],
        unusable_books=counts_['unusable_books']-sum(old), skipped_after_stale_books=len(skipped),
        unrequested_books=counts_['not_acquired_books']-len(skipped),
        stale_refused_markets=sum(any(t['first_reason'] == STALE for t in p) for p in pairs),
        fee_bounded_pairs=sum(any(t['fee_state'] == 'BOUNDED_MIDPOINT' for t in p) for p in known))
    return counts_


def analyze(root,started,receipts,evaluated,finished_monotonic_ns=None):
    config=read_record(root/'config.json')
    schema,all_horizons,days=mode(config)
    pipeline = schema == V2_PIPELINE_SCHEMA
    priority = pipeline or schema == V2_PRIORITY_SCHEMA
    research_v2 = priority or schema == V2_SCHEMA
    body=lambda name:read_bytes(root/'op-000001'/name,CONFIG['max_body_bytes'])
    entries,selected,coverage=catalog(receipts,body,started['as_of_ns'],
        all_horizons=all_horizons,days=days,research_v2=research_v2,priority=priority)
    lane_rows=coverage.pop('lanes',None)
    rows=[item[1] for item in entries]
    books=[r for r in receipts if r['endpoint_kind']=='BOOK']
    expected_pairs=[(item,t) for item in selected for t in sorted(item[2],key=int)]
    expected=[venue.clob_book_url(t) for item,t in expected_pairs]
    if pipeline:
        upcoming, book_stop, bound, skipped = v2_pipeline_books(selected, books, body, started)
    else:
        require([r['url'] for r in books]==expected[:len(books)])
    tokens=[]
    ordinal=0
    for item in selected:
        original=item[2]
        for token in sorted(original,key=int):
            receipt=bound.get(token) if pipeline else books[ordinal] if ordinal<len(books) else None
            ordinal+=1
            if research_v2:
                source = receipts[item[1]['source_request_index']-1]
                tokens.append(v2_economics(item,token,original.index(token),receipt,body,evaluated,
                                           started,source['received_utc'],pipeline=pipeline))
                if pipeline and token in skipped:
                    tokens[-1]['first_reason'] = SKIPPED
            else:
                tokens.append(economics(item,token,original.index(token),receipt,body,evaluated))
    if research_v2:
        require(type(finished_monotonic_ns) is int and finished_monotonic_ns >=
                max((r['received_monotonic_ns'] for r in receipts), default=started['started_monotonic_ns']))
        stopped, book_index, page_hashes = None, 0, set()
        pages, paged = [], False
        for receipt in receipts:
            require(stopped is None)
            if priority and receipt['endpoint_kind'] == 'DISCOVERY':
                require(not paged)  # no page may follow the first eligible prefix
                pages.append(receipt)
                stopped, paged, _ = v2_priority_step(pages, page_hashes, body, started)
            elif receipt['endpoint_kind'] == 'BOOK':
                require(not priority or paged)
                if pipeline:
                    continue  # order, skips and the stop were re-derived above
                item, position = expected_pairs[book_index]
                book_index += 1
                stopped = v2_receipt_stop(receipt, body, started, item, position)
            else:
                stopped = v2_receipt_stop(receipt, body, started)
                if stopped is None:
                    page = source_body(receipt, body)
                    fingerprint = digest(canonical(page))
                    if len(page)==100 and fingerprint in page_hashes:
                        stopped = 'SORT_OR_PAGINATION_UNVERIFIED'
                    page_hashes.add(fingerprint)
        if pipeline and stopped is None:
            stopped = book_stop
        expired = finished_monotonic_ns-started['started_monotonic_ns'] >= 240*NS
        if stopped is None and expired:
            stopped = 'ACQUISITION_EXPIRED'
        if stopped is None:
            require((paged if priority else coverage['stop_reason'] in ('PAGE_BOUND_REACHED','COVERAGE_TRUNCATED'))
                    and (upcoming is None if pipeline else len(books) == len(expected)))
    categories={}
    for market,row,ts,end,label,malformed in entries:
        c=categories.setdefault(row['category_key'],record('category',category_key=row['category_key'],
            label=label,market_count=0,malformed_count=0))
        c['market_count']+=1
        c['malformed_count']+=int(malformed)
    category_rows=[categories[k] for k in sorted(categories)]
    coverage.update(status_counts=counts(rows,'status_state',('ACTIVE','INACTIVE','UNKNOWN')),
        protocol_counts=counts(rows,'protocol_state',('CTF','V2','UNKNOWN')),
        time_counts=counts(rows,'time_state',TIME_STATES),
        selection_counts=counts(rows,'selection_state',((V2_SELECTED,V2_UNACQUIRED,'INELIGIBLE')
                                 if research_v2 else ('SELECTED','NOT_ACQUIRED','INELIGIBLE'))),
        filter_counts=counts(rows,'filter_state',('MATCH','FILTER_MISMATCH','UNKNOWN')),
        fee_method_counts=counts(tokens,'fee_method',(('V2_MARKET_SCHEDULE','V2_MIDPOINT_BOUND','UNKNOWN') if pipeline else
            ('V2_MARKET_SCHEDULE','UNKNOWN') if research_v2 else
            ('TOP_LEVEL_CATEGORY','DOCUMENTED_WORST_CASE_CATEGORY_UNKNOWN','UNKNOWN'))),
        book_counts=dict(AVAILABLE=sum(r['body_state']=='AVAILABLE' for r in books),
            FRESH=sum(t['dimension_codes']['freshness']=='PASS' for t in tokens),
            STALE=sum(t['dimension_codes']['freshness']=='FAIL' for t in tokens),
            INVALID=sum(r['body_state'] in ('INVALID','OVERSIZE') for r in books),
            UNAVAILABLE=sum(r['body_state']=='UNAVAILABLE' for r in books),
            NOT_ACQUIRED=len(expected)-len(books)))
    incomplete=(coverage['stop_reason']!='PAGE_BOUND_REACHED' or coverage['conflicting_ids']
        or any(r['body_state']!='AVAILABLE' for r in receipts)
        or any(t['state']==UNKNOWN for t in tokens)
        or any(r['filter_state']!='MATCH' for r in rows)
        or any(r['selection_state']=='NOT_ACQUIRED' or r['time_state'] in TIME_STATES[:4]
               or r['status_state']=='UNKNOWN' or r['protocol_state']=='UNKNOWN' for r in rows)
        or any(r['time_state']=='IN_WINDOW' and r['selection_state']=='INELIGIBLE' for r in rows))
    summary=record('summary',assessment='V2_PIPELINE_RESEARCH_ONLY' if pipeline else 'V2_PRIORITY_RESEARCH_ONLY' if priority else 'V2_RESEARCH_ONLY' if research_v2 else
        'EVIDENCE_INCOMPLETE' if incomplete else 'MECHANICS_OBSERVATIONS_COMPLETE_FOR_CAPTURE',
        category_count=len(categories),market_count=len(rows),in_window_count=sum(r['time_state']=='IN_WINDOW' for r in rows),
        selected_market_count=len(selected),unacquired_market_count=sum(
            r['selection_state']==(V2_UNACQUIRED if research_v2 else 'NOT_ACQUIRED') for r in rows),
        book_count=len(books),fresh_book_count=coverage['book_counts']['FRESH'],
        possible_count=sum(t['state']==POSSIBLE for t in tokens),minimum_failure_count=sum(t['state']==MINIMUM for t in tokens),
        inconclusive_count=len(tokens) if research_v2 else sum(t['state']==UNKNOWN for t in tokens),
        resolution_within_120m_confirmed_count=0,
        external_universe_completeness='UNPROVEN',claim='RESEARCH_ONLY')
    values=dict(schema_version=schema,config_sha256=started['config_sha256'],
        started_sha256=digest(read_bytes(root/'op-000001/started.json')),as_of_utc=started['as_of_utc'],
        mechanics_evaluated_ns=evaluated,fee_policy_version=config['fee_policy_version'],
        sources=[record('source',request_index=r['request_index'],receipt_sha256=digest(canonical(r)+b'\n'),
                        raw_sha256=r['raw_sha256']) for r in receipts],coverage=record('coverage',**coverage),
        categories=category_rows,markets=rows,tokens=tokens,summary=summary)
    manifest=record('manifest',**values) if days is None else record('strat_manifest',**values,lanes=lane_rows)
    if research_v2:
        manifest.update(research_gaps=list(V2_GAPS), acquisition_stop_reason=stopped or 'BOUNDED_COMPLETE',
                        finished_monotonic_ns=finished_monotonic_ns)
    if priority:
        manifest['pair_counts'] = v2_pipeline_counts(tokens, skipped) if pipeline else v2_pair_counts(tokens)
    return manifest


def late(begun, received, started):
    """At or past the 15 s request deadline or the 240 s acquisition deadline."""
    return received-begun >= 15*NS or received-started['started_monotonic_ns'] >= 240*NS


def terminal(status='BLOCKED',manifest_sha256=None,summary=None,schema=SCHEMA):
    return record('terminal',schema_version=schema,status=status,
        error_codes=[] if status=='COMPLETED' else ['CAPTURE_REFUSED'],manifest_sha256=manifest_sha256,summary=summary)


def run(scratch_dir, *, transport=None, clock_ns=time.time_ns, monotonic=time.monotonic,
        all_horizons=False, horizon_days=None, research_v2=False, research_v2_priority=False,
        research_v2_pipeline=False):
    root=None
    owned=False
    schema=(V2_PIPELINE_SCHEMA if research_v2_pipeline is True else V2_PRIORITY_SCHEMA if research_v2_priority is True
            else V2_SCHEMA if research_v2 is True else SCHEMA)
    try:
        if horizon_days is not None:
            require(all(flag is False for flag in (all_horizons,research_v2,research_v2_priority,research_v2_pipeline)))
            config=strat_config(horizon_days);schema=STRAT_SCHEMA
        root=safe(scratch_dir)
        if not root.exists(): root.mkdir(mode=0o700)
        require(root.is_dir() and not any(root.iterdir()))
        profiles = (all_horizons, research_v2, research_v2_priority, research_v2_pipeline)
        require(all(type(flag) is bool for flag in profiles) and sum(profiles) <= 1)
        pipeline = research_v2_pipeline
        priority = pipeline or research_v2_priority
        if horizon_days is None:
            config = V2_PIPELINE_CONFIG if pipeline else V2_PRIORITY_CONFIG if priority else V2_CONFIG if research_v2 else dict(CONFIG,window_s=0) if all_horizons else CONFIG
            schema = config['schema_version']
        write(root/'config.json',config)
        op=root/'op-000001';op.mkdir(mode=0o700)
        owned=True
        as_of=clock_ns()//1000*1000
        mono=monotonic();deadline=mono+240
        started=record('started',schema_version=schema,as_of_utc=utc(as_of),as_of_ns=as_of,
            started_monotonic_ns=int(mono*NS),config_sha256=digest(read_bytes(root/'config.json')))
        write(op/'started.json',started)
        receipts=[]

        def collect(kind,url):
            require(len(receipts)<config['request_cap'] and monotonic()<deadline)
            checked_url(url,as_of)
            i=len(receipts)+1
            start=utc(clock_ns()//1000*1000);sm=int(monotonic()*NS)
            request=record('request',schema_version=schema,request_index=i,endpoint_kind=kind,
                url=url,started_utc=start,started_monotonic_ns=sm)
            write(op/f'request-{i:02d}.started.json',request)
            status_class,raw='TRANSPORT_UNAVAILABLE',None
            try:
                remaining=deadline-monotonic()
                require(remaining>0)
                status_class,raw=(transport or (priority_read if priority else public_read))(
                    url,min(15,remaining),CONFIG['max_body_bytes'])
                require(status_class in ('HTTP_2XX','HTTP_4XX','HTTP_5XX','REDIRECT_REFUSED','TRANSPORT_UNAVAILABLE','TIMEOUT','OVERSIZE')
                        or priority and status_class==READ_DEADLINE)
            except Exception:
                status_class,raw='TRANSPORT_UNAVAILABLE',None
            if priority:
                # Freeze arrival before parsing; a late body is never stored or accepted.
                arrived_ns,arrived_mono=clock_ns()//1000*1000,int(monotonic()*NS)
                if status_class=='HTTP_2XX' and late(sm,arrived_mono,started):
                    status_class,raw=READ_DEADLINE,None
            state='UNAVAILABLE';name=sha=None;size=0
            if status_class=='OVERSIZE' or isinstance(raw,bytes) and len(raw)>CONFIG['max_body_bytes']:
                status_class,state='OVERSIZE','OVERSIZE'
            elif status_class=='HTTP_2XX' and isinstance(raw,bytes):
                name=f'raw-{i:02d}.bin';sha=digest(raw);size=len(raw)
                with safe(op/name).open('xb') as stream:stream.write(raw)
                try:
                    parsed=venue.decode_public_json(raw)
                    canonical(parsed)
                    require((kind=='DISCOVERY' and type(parsed) is list and len(parsed)<=100 and all(type(x) is dict for x in parsed))
                            or (kind=='BOOK' and type(parsed) is dict))
                    state='AVAILABLE'
                except Exception:state='INVALID'
            if not priority:
                arrived_ns,arrived_mono=clock_ns()//1000*1000,int(monotonic()*NS)
            receipt=record('receipt',**request,received_utc=utc(arrived_ns),
                received_monotonic_ns=arrived_mono,status_class=status_class,body_state=state,
                raw_file=name,raw_sha256=sha,byte_count=size)
            write(op/f'receipt-{i:02d}.json',receipt);receipts.append(receipt)
            return receipt

        body=lambda n:read_bytes(op/n,CONFIG['max_body_bytes'])
        # shortcut: each page replays earlier pages (<=20, O(n^2) parses inside the 240 s budget); cache bodies if pages grow.
        while horizon_days is not None and monotonic()<deadline:
            planned=lanes(receipts,body,as_of,horizon_days)[2]
            if planned is None:break
            collect('DISCOVERY',planned)
        page_hashes=set()
        halted=False
        selected=[]
        for offset in range(0,2000,100) if horizon_days is None else ():
            if monotonic()>=deadline:break
            receipt=collect('DISCOVERY',discovery_url(offset,as_of,all_horizons=all_horizons))
            if priority:
                stopped,paged,selected=v2_priority_step(receipts,page_hashes,body,started)
                halted=stopped is not None
                if paged:break
                continue
            if research_v2 and v2_receipt_stop(receipt,body,started):
                halted=True
                break
            if receipt['body_state']!='AVAILABLE':break
            page=source_body(receipt,body)
            page_hash=digest(canonical(page))
            if research_v2 and len(page)==100 and page_hash in page_hashes:
                halted=True
            if len(page)<100 or page_hash in page_hashes:break
            page_hashes.add(page_hash)
        if not priority:
            _,selected,_=catalog(receipts,body,as_of,all_horizons=all_horizons,days=horizon_days,research_v2=research_v2)
        pages=len(receipts)
        while pipeline and not halted and monotonic()<deadline:
            upcoming,_,_,_=v2_pipeline_books(selected,receipts[pages:],body,started)
            if upcoming is None:break
            collect('BOOK',venue.clob_book_url(upcoming[1]))
        for item in () if pipeline else selected:
            if halted or len(receipts)+2>64:break
            for token in sorted(item[2],key=int):
                if monotonic()>=deadline:break
                receipt=collect('BOOK',venue.clob_book_url(token))
                if (research_v2 or priority) and v2_receipt_stop(receipt,body,started,item,token):
                    halted=True
                    break
        evaluated=clock_ns()//1000*1000
        with localcontext() as context:
            context.prec=80
            manifest=analyze(root,started,receipts,evaluated,
                             int(monotonic()*NS) if research_v2 or priority else None)
        write(op/'manifest.json',manifest)
        result=terminal('COMPLETED',digest(read_bytes(op/'manifest.json')),manifest['summary'],schema=schema)
        write(op/'terminal.json',result)
        write(root/'index-op-000001.json',record('index',operation='op-000001',terminal_sha256=digest(read_bytes(op/'terminal.json'))))
        return result
    except Exception:
        # Never repair a partial operation or expose input/exception text.
        result=terminal(schema=schema)
        if owned:
            try:
                if not (op/'terminal.json').exists():
                    write(op/'terminal.json',result)
                if not (root/'index-op-000001.json').exists():
                    write(root/'index-op-000001.json',record('index',operation='op-000001',
                        terminal_sha256=digest(read_bytes(op/'terminal.json'))))
            except (OSError,ValueError):
                pass  # incomplete storage remains unverifiable; never repair it
        return result


def verify(scratch_dir):
    result=record('verify',schema_version=SCHEMA,status='BLOCKED',error_codes=['VERIFY_REFUSED'],
        manifest_sha256=None,verified_operation_count=0,network_attempts=0,provider_dispatches=0)
    try:
        root=safe(scratch_dir);op=root/'op-000001'
        require({p.name for p in root.iterdir()}=={'config.json','op-000001','index-op-000001.json'})
        config=read_record(root/'config.json')
        schema,all_horizons,days=mode(config)
        pipeline = schema == V2_PIPELINE_SCHEMA
        priority = pipeline or schema == V2_PRIORITY_SCHEMA
        research_v2 = priority or schema == V2_SCHEMA
        if research_v2:
            result['schema_version'] = schema
        started=read_record(op/'started.json')
        require(set(started)==set(FIELDS['started']) and started['schema_version']==schema
            and type(started['as_of_ns']) is int and utc(started['as_of_ns'])==started['as_of_utc']
            and started['config_sha256']==digest(read_bytes(root/'config.json')))
        manifest=read_record(op/'manifest.json')
        evaluated=manifest['mechanics_evaluated_ns']
        require(type(evaluated) is int and evaluated>=started['as_of_ns'])
        receipts=[];expected_files={'started.json','manifest.json','terminal.json'};books=False;pages=0
        body=lambda n:read_bytes(op/n,CONFIG['max_body_bytes'])
        discovery_stopped=False;page_hashes=set()
        previous_received=started['started_monotonic_ns']
        paths=sorted(op.glob('receipt-*.json'));require(len(paths)<=config['request_cap'])
        for i,path in enumerate(paths,1):
            require(path.name==f'receipt-{i:02d}.json')
            receipt=read_record(path);require(set(receipt)==set(FIELDS['receipt']))
            require(type(receipt['request_index']) is int and receipt['request_index']==i
                and receipt['schema_version']==schema and receipt['endpoint_kind'] in ('DISCOVERY','BOOK'))
            if receipt['endpoint_kind']=='DISCOVERY' and days is not None:
                require(not books and receipt['url']==lanes(receipts,body,started['as_of_ns'],days)[2])
            elif receipt['endpoint_kind']=='DISCOVERY':
                require(not books and not discovery_stopped and pages<20 and receipt['url']==discovery_url(pages*100,started['as_of_ns'],all_horizons=all_horizons));pages+=1
            else:
                # analyze() re-derives the priority profile's exact earlier page boundary.
                require(not research_v2 or priority or discovery_stopped or pages==20)
                books=True
            checked_url(receipt['url'],started['as_of_ns'])
            require(started['as_of_ns']<=timestamp(receipt['started_utc'])<=timestamp(receipt['received_utc'])<=evaluated)
            require(type(receipt['started_monotonic_ns']) is int and type(receipt['received_monotonic_ns']) is int
                and previous_received<=receipt['started_monotonic_ns']<=receipt['received_monotonic_ns'])
            require(receipt['received_monotonic_ns']-receipt['started_monotonic_ns']<=30*NS
                and receipt['received_monotonic_ns']-started['started_monotonic_ns']<=255*NS)
            previous_received=receipt['received_monotonic_ns']
            require(receipt['status_class'] in ('HTTP_2XX','HTTP_4XX','HTTP_5XX','REDIRECT_REFUSED','TRANSPORT_UNAVAILABLE','TIMEOUT','OVERSIZE')
                    or priority and receipt['status_class']==READ_DEADLINE)
            if priority:
                # A deadline claim and an accepted body must both agree with the recorded clock.
                overdue=late(receipt['started_monotonic_ns'],receipt['received_monotonic_ns'],started)
                require(overdue if receipt['status_class']==READ_DEADLINE else
                        receipt['status_class']!='HTTP_2XX' or not overdue)
            require(receipt['body_state'] in ('AVAILABLE','UNAVAILABLE','INVALID','OVERSIZE'))
            require(receipt['started_monotonic_ns']-started['started_monotonic_ns']<240*NS)
            request={k:receipt[k] for k in FIELDS['request']}
            name=f'request-{i:02d}.started.json'
            require(read_record(op/name)==request)
            expected_files.update((name,path.name))
            if receipt['raw_file'] is not None:
                require(receipt['raw_file']==f'raw-{i:02d}.bin')
                raw=read_bytes(op/receipt['raw_file'],CONFIG['max_body_bytes'])
                require(type(receipt['byte_count']) is int and receipt['byte_count']==len(raw) and digest(raw)==receipt['raw_sha256'])
                expected_files.add(receipt['raw_file'])
                require(receipt['status_class']=='HTTP_2XX' and receipt['body_state'] in ('AVAILABLE','INVALID'))
                probe=dict(receipt,body_state='AVAILABLE')
                try:
                    parsed=source_body(probe,lambda n:read_bytes(op/n,CONFIG['max_body_bytes']))
                    valid=True
                except Exception:
                    valid=False
                require((receipt['body_state']=='AVAILABLE') is valid)
            else:
                require(receipt['body_state'] in ('UNAVAILABLE','OVERSIZE') and receipt['raw_sha256'] is None and receipt['byte_count']==0)
                require((receipt['body_state']=='OVERSIZE') == (receipt['status_class']=='OVERSIZE'))
            if receipt['endpoint_kind']=='DISCOVERY':
                if receipt['body_state']!='AVAILABLE':discovery_stopped=True
                else:
                    fingerprint=digest(canonical(parsed))
                    discovery_stopped=len(parsed)<100 or fingerprint in page_hashes
                    page_hashes.add(fingerprint)
            receipts.append(receipt)
        require({p.name for p in op.iterdir()}==expected_files)
        with localcontext() as context:
            context.prec=80
            derived=analyze(root,started,receipts,evaluated,
                            manifest.get('finished_monotonic_ns') if research_v2 else None)
        require(canonical(derived)==canonical(manifest))
        sha=digest(read_bytes(op/'manifest.json'))
        require(read_record(op/'terminal.json')==terminal('COMPLETED',sha,derived['summary'],schema=schema))
        require(read_record(root/'index-op-000001.json')==record('index',operation='op-000001',terminal_sha256=digest(read_bytes(op/'terminal.json'))))
        result.update(status=V2_PIPELINE_VERIFIED if pipeline else V2_PRIORITY_VERIFIED if priority else V2_VERIFIED if research_v2 else 'VERIFIED',
                      error_codes=[],manifest_sha256=sha,verified_operation_count=1)
    except Exception:
        pass
    return result


class Parser(argparse.ArgumentParser):
    def error(self,message):
        raise Refused()


def main(argv=None):
    try:
        parser=Parser(description=__doc__)
        parser.add_argument('command',choices=['run','verify'])
        parser.add_argument('--scratch-dir',required=True)
        profile=parser.add_mutually_exclusive_group()
        profile.add_argument('--horizon-days',type=int)
        profile.add_argument('--research-v2',action='store_true')
        profile.add_argument('--research-v2-priority',action='store_true')
        profile.add_argument('--research-v2-pipeline',action='store_true')
        args=parser.parse_args(argv)
        require(args.command=='run' or not (args.horizon_days is not None or args.research_v2
                or args.research_v2_priority or args.research_v2_pipeline))
        horizon={} if args.horizon_days is None else dict(horizon_days=args.horizon_days)
        result=(run(args.scratch_dir,research_v2=args.research_v2,research_v2_priority=args.research_v2_priority,
                    research_v2_pipeline=args.research_v2_pipeline,**horizon)
                if args.command=='run' else verify(args.scratch_dir))
    except Exception:
        result=terminal()
    print(canonical(result).decode('utf-8'))
    return 0 if result['status'] in ('COMPLETED','VERIFIED',V2_VERIFIED,V2_PRIORITY_VERIFIED,V2_PIPELINE_VERIFIED) else 1


if __name__=='__main__':
    raise SystemExit(main())
