from enum import Enum


class PulperID(str, Enum):
    CQSJ1 = "CQSJ1"
    CQSJ2 = "CQSJ2"
    DQSJ = "DQSJ"
    CQSJ = "CQSJ"
    CDSJ = "CDSJ"
    DSSJ = 'DSSJ'


class TankID(str, Enum):
    CQMQ1 = "CQMQ1"
    CQMQ2 = "CQMQ2"
    CHMH12 = "CHMH12"
    CQMH11 = "CQMH11"
    DQMQ = "DQMQ"
    DQMH11 = "DQMH11"
    DQMH12 = "DQMH12"
    ZHIJI12 = "ZHIJI12"
    ZHIJI11 = "ZHIJI11"


class LinkID(str, Enum):
    CQSJ1_TO_CQMQ1 = "CQSJ1_to_CQMQ1"
    CQSJ1_TO_CQMQ2 = "CQSJ1_to_CQMQ2"
    CQSJ2_TO_CQMQ1 = "CQSJ2_to_CQMQ1"
    CQSJ2_TO_CQMQ2 = "CQSJ2_to_CQMQ2"
    CQSJ2_TO_DQMQ = "CQSJ2_to_DQMQ"
    DQSJ_TO_DQMQ = "DQSJ_to_DQMQ"
    CQMQ1_TO_CHMH12 = "CQMQ1_to_CHMH12"
    CQMQ2_TO_CQMH11 = "CQMQ2_to_CQMH11"
    DQMQ_TO_DQMH11 = "DQMQ_to_DQMH11"
    DQMQ_TO_DQMH12 = "DQMQ_to_DQMH12"
    CHMH12_TO_ZHIJI12 = "CHMH12_to_ZHIJI12"
    CQMH11_TO_ZHIJI11 = "CQMH11_to_ZHIJI11"
    DQMH11_TO_ZHIJI11 = "DQMH11_to_ZHIJI11"
    DQMH12_TO_ZHIJI11 = "DQMH12_to_ZHIJI11"
    DQMH12_TO_ZHIJI12 = "DQMH12_to_ZHIJI12"


class RoutingPlanID(str, Enum):
    # CQSJ1 plans
    CQSJ1_PLAN_CQMQ1_CQMH12 = "plan_cqmq1_cqmh1"
    CQSJ1_PLAN_CQMQ2_CQMH11 = "plan_cqmq2_cqmh2"
    CQSJ1_PLAN_BOTH_CQMQ1_CQMQ2 = "plan_both_cqmq1_cqmq2"

    # CQSJ2 plans
    CQSJ2_PLAN_CQMQ1_CQMH12 = "plan_cqmq1_cqmh1"
    CQSJ2_PLAN_CQMQ2_CQMH11 = "plan_cqmq2_cqmh2"
    CQSJ2_PLAN_BOTH_CQMQ1_CQMQ2 = "plan_both_cqmq1_cqmq2"
    CQSJ2_PLAN_DQMQ_DQMH11 = "plan_dqmq_dqmh1"
    CQSJ2_PLAN_DQMQ_DQMH12 = "plan_dqmq_dqmh2"
    CQSJ2_PLAN_BOTH_DQMH = "plan_both_dqmh"

    # DQSJ plans
    DQSJ_PLAN_DQMQ_DQMH11 = "plan_dqmq_dqmh1"
    DQSJ_PLAN_DQMQ_DQMH12 = "plan_dqmq_dqmh2"
    DQSJ_PLAN_BOTH_DQMH = "plan_both_dqmh"


__all__ = ["PulperID", "TankID", "LinkID", "RoutingPlanID"]
