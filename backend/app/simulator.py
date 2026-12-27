"""Legacy v1 simulator placeholder.

ProofVend 2.0 implements controlled simulation via:
    POST /api/v2/transactions/{transaction_id}/simulate-dispense
which strictly checks machine.operating_mode == 'SIMULATION' and refuses HARDWARE mode.
"""
