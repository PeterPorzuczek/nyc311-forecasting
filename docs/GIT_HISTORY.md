# Git identity correction

Personal author and committer contact metadata was normalized at the author request.
Historical source trees and published release files were not changed. Git commit
and annotated tag identifiers changed because identity metadata is part of their hash.

Earlier verification reports and Zenodo archives retain their original identifiers.
Use the [identity map](https://github.com/PeterPorzuczek/nyc311-forecasting/releases/download/v1.1.2/nyc311-forecasting.identity-map.json)
to connect the old and corrected history. The map records the identical source tree
for every tag and maps the individual commits.

When updating an existing checkout, fetch the remote and create a clean checkout
from the selected branch or tag. Preserve local work before replacing a branch.
