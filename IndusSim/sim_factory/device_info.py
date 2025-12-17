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


    SZSH = "SZSH"

    # 精浆 / 中间
    _1CQMJ = "1CQMJ"
    _2CQMJ = "2CQMJ"
    _3CQMJ = "3CQMJ"
    GNMJ = "GNMJ"

    # 抹后
    _12CQMH = "12CQMH"
    _11CQMH = "11CQMH"
    _12DQMH = "12DQMH"
    _11DQMH = "11DQMH"

    # 纸机前
    _12HGHH = "12HGHH"
    _12QZHH = "12QZHH"
    _11HGHH = "11HGHH"
    _11QZHH = "11QZHH"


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
    # 碎浆机 → 抹前
    CQSJ_TO_CQMQ1 = "CQSJ_to_CQMQ1"
    CQSJ_TO_CQMQ2 = "CQSJ_to_CQMQ2"

    CDQSJ_TO_CQMQ1 = "CDQSJ_to_CQMQ1"
    CDQSJ_TO_DQMQ = "CDQSJ_to_DQMQ"

    DSSJ_TO_SZSH = "DSSJ_to_SZSH"
    DSSJ_TO_DQMQ = "DSSJ_to_DQMQ"

    # 抹前 → 精浆
    CQMQ1_TO_1CQMJ = "CQMQ1_to_1CQMJ"
    _1CQMJ_TO_2CQMJ = "1CQMJ_to_2CQMJ"
    _2CQMJ_TO_12CQMH = "2CQMJ_to_12CQMH"

    CQMQ2_TO_3CQMJ = "CQMQ2_to_3CQMJ"
    _3CQMJ_TO_11CQMH = "3CQMJ_to_11CQMH"

    DQMQ_TO_GNMJ = "DQMQ_to_GNMJ"
    GNMJ_TO_12DQMH = "GNMJ_to_12DQMH"
    GNMJ_TO_11DQMH = "GNMJ_to_11DQMH"

    # 抹后 → 纸机
    _12CQMH_TO_12HGHH = "12CQMH_to_12HGHH"
    _12CQMH_TO_12QZHH = "12CQMH_to_12QZHH"

    _11CQMH_TO_11HGHH = "11CQMH_to_11HGHH"
    _11CQMH_TO_11QZHH = "11CQMH_to_11QZHH"

    _12DQMH_TO_12HGHH = "12DQMH_to_12HGHH"
    _12DQMH_TO_12QZHH = "12DQMH_to_12QZHH"

    _11DQMH_TO_11HGHH = "11DQMH_to_11HGHH"
    _11DQMH_TO_11QZHH = "11DQMH_to_11QZHH"

    # SZSH → 纸机
    SZSH_TO_11HGHH = "SZSH_to_11HGHH"
    SZSH_TO_11QZHH = "SZSH_to_11QZHH"
    SZSH_TO_12HGHH = "SZSH_to_12HGHH"
    SZSH_TO_12QZHH = "SZSH_to_12QZHH"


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


    # ===== CQSJ =====
    CQSJ_PLAN_CQMQ1_12 = "plan_cqmq1_12"
    CQSJ_PLAN_CQMQ2_11 = "plan_cqmq2_11"
    CQSJ_PLAN_BOTH_11_12 = "plan_both_11_12"

    # ===== CDQSJ =====
    CDQSJ_PLAN_CQMQ1_12 = "plan_cqmq1_12"
    CDQSJ_PLAN_DQMQ_12 = "plan_dqmq_12"
    CDQSJ_PLAN_DQMQ_11 = "plan_dqmq_11"
    CDQSJ_PLAN_BOTH_11_12 = "plan_both_11_12"

    # ===== DSSJ =====
    DSSJ_PLAN_SZSH_11 = "plan_szsh_11"
    DSSJ_PLAN_SZSH_12 = "plan_szsh_12"
    DSSJ_PLAN_SZSH_11_12 = "plan_szsh_11_12"
    DSSJ_PLAN_DQMQ_11 = "plan_dqmq_11"
    DSSJ_PLAN_DQMQ_12 = "plan_dqmq_12"
    DSSJ_PLAN_DQSJ_11_12 = "plan_dqsj_11_12"

__all__ = ["PulperID", "TankID", "LinkID", "RoutingPlanID"]
