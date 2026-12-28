"""The decision-tree models. They need no PyTorch, so the website can train them live (backend/workflow.py)."""
import xgboost as xgb

HALF_LIFE = 8        # a label that is 8 steps old counts half as much as a new one


def age_weight(step, now):
    return 0.5 ** ((now - step) / HALF_LIFE)


def train_tree_teacher(x, y, step, now, seed=0, jobs=1, callbacks=None):
    """A bank's XGBoost teacher: 200 trees, trained only on the bank's own confirmed transactions."""
    model = xgb.XGBClassifier(n_estimators=200, max_depth=6, learning_rate=0.1, subsample=0.8, colsample_bytree=0.3,
                              tree_method="hist", n_jobs=jobs, random_state=seed, callbacks=callbacks)
    return model.fit(x, y, sample_weight=age_weight(step, now))


def train_tree_student(x, answers, importance, seed=0, jobs=1):
    """The student we deploy: 150 small decision trees. It never sees a label, only the blended answers."""
    model = xgb.XGBRegressor(objective="reg:logistic", n_estimators=150, max_depth=6, learning_rate=0.2, max_bin=64,
                             colsample_bytree=0.3, tree_method="hist", n_jobs=jobs, random_state=seed)
    return model.fit(x, answers, sample_weight=importance)
