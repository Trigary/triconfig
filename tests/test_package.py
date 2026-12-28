import triconfig
import triconfig.mixin.base as mixin_base
import triconfig.mixin.root as mixin_root
from triconfig import annotation, main, mixin, typedef
from triconfig.annotation import DefaultVal, MergeMeta
from triconfig.main import ConfigBase, load_config
from triconfig.mixin import DefaultsMixin, mixin_exactly_one
from triconfig.typedef import FrozenDict, StrP, VariableName


def test_public_exports_are_available_from_root_and_subpackages() -> None:
    packages = [annotation, main, mixin, mixin_base, mixin_root, typedef]
    assert isinstance(triconfig.__all__, list)
    for package in packages:
        assert isinstance(package.__all__, list)
        assert all(hasattr(package, name) for name in package.__all__)

    subpackage_exports = {name: getattr(package, name) for package in packages for name in package.__all__}
    assert set(subpackage_exports) == set(triconfig.__all__)
    for name in triconfig.__all__:
        assert getattr(triconfig, name) is subpackage_exports[name]

    assert DefaultVal is triconfig.DefaultVal
    assert MergeMeta is triconfig.MergeMeta
    assert ConfigBase is triconfig.ConfigBase
    assert load_config is triconfig.load_config
    assert DefaultsMixin is triconfig.DefaultsMixin
    assert mixin_exactly_one is triconfig.mixin_exactly_one
    assert FrozenDict is triconfig.FrozenDict
    assert StrP is triconfig.StrP
    assert VariableName is triconfig.VariableName
