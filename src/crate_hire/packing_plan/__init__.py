"""玉器配箱决策层：在租箱入口回执之上做精确冲击/预算/车位调度与合装优化。"""

from .planner import RULES_RELEASE, solve, write_json

__all__ = ['RULES_RELEASE', 'solve', 'write_json']
