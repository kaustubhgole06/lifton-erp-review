ACTIONS = ["shared.references"] + [
    "install." + x
    for x in "view plan configure gad submit review approve activity assign bill material inspect handover files report export".split()
]
