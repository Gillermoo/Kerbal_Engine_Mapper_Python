from Stages.AsparagusStage import DropStagingStage


class SausageStage(DropStagingStage):
    """Fixed set of engines for the whole flight; k equal tank blocks are emptied and dropped in turn."""
    family = 'Sausage'


class LinearDropStage(DropStagingStage):
    """Single stage (one tank block, nothing dropped) solved with the same model, for comparison."""
    family = 'Linear'
