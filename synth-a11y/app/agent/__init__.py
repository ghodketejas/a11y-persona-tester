"""Checkpoint 6: provider-agnostic AI planning (data in, data out).

Nothing in this package can reach a browser, the executor, the verifier, the
database or fixture source. A provider receives one serialized, bounded JSON
document and returns text that ``protocol.parse_agent_reply`` validates into
exactly one proposed action or a stop. All authority stays with the task
executor (persona policy + Scope Guard) and the trusted verifier.
"""
