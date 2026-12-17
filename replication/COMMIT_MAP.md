# Commit map: run manifests → public history

The run manifests in `replication/results/results_open/` record the code commit of the working repository
at run time. When the replication materials were merged into this public repository, the history was
rebuilt, so those commits have new hashes here. Their file trees are byte-identical, i.e. exactly the same
code ran.

| Manifest `code_commit` | Manifests | Public commit | Tree hash (identical in both) | Message |
|---|---|---|---|---|
| `787aa2e4487fcaa801334e7369d95943a87ec2b7` | 33 | `ce613fc4fe457c5bbdc6e6620df3b9735966d88a` | `4f38f87ba93d39e1f32cf1cc0925125eca839ee3` | Add pre-registered analysis script and synthetic smoke-test generator |
| `0cf6a0fb3d9672500f4814446f4573bb607307ad` | 27 | `b879b776199ae791515a0b865b9d105aa1cda334` | `99ebf1152d1c65dd433e0cc5ded852ed3fa023ef` | Add LaTeX table generator; figure label/minus fixes |

Check: `git rev-parse ce613fc^{tree}` and `git rev-parse b879b77^{tree}`.
