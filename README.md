# buildsystem-config

Configuration for an experimental ROS 2 build system. The system itself is in
[buildsystem](https://github.com/ros2ci-system/buildsystem).

**This is a test project. It is not an official ROS project, and nothing here
is connected to the ROS build farm or to any official ROS infrastructure.**

## Images

Each directory under `images/` is the build context of one job image: a build
file and anything it copies in.

| Directory | Base | For |
|---|---|---|
| `images/ubuntu-26.04` | Ubuntu 26.04 | Linux builds on Ubuntu |
| `images/almalinux-10` | AlmaLinux 10 | Linux builds on RHEL 10 and its rebuilds |
| `images/windows-ltsc2025` | Windows Server LTSC 2025 | Windows builds |
| `images/ubuntu-22.04-tools` | Ubuntu 22.04 | The tool packages, built once for every Ubuntu and Debian target |
| `images/almalinux-10-tools` | AlmaLinux 10 | The tool packages that are RPMs, such as bloom-rpm-macros, built from a spec kept in the rosdistro |

These hold the base operating system and the build tools: a compiler, CMake,
git and Python. On Windows they hold the Visual Studio build tools and pixi.
The dependencies of what is being built are not in the image; a job installs
them when it starts.

Nor are the tools a job runs that are tool packages: colcon, vcstool,
catkin_pkg, rosdep and rosdoc2 on Ubuntu, and bloom-rpm-macros on RHEL. The
build system builds and publishes those itself, and a job installs them from
the repository it is given, when it starts: its `tool_packages` parameter
names them. So an image needs no package repository but its distribution's,
is the same wherever it is built, and does not keep a tool that has since
been published again. The image holds what those tools need of the
distribution, so that little is left to install. No image takes anything from
a ROS package repository.

The two tools images hold none of this and need none of it. The tools check
and the tool archive job run on the Ubuntu one for that reason: they come
before any tool is built.

An image is a cache. No job's result may depend on which image it started
from, so a job brings itself up to date when it starts.

To store an image's context on a coordinator and build it:

```
ci-admin store-context ubuntu-26.04.tar images/ubuntu-26.04
ci-admin submit --pool release --os linux --arch amd64 --job build-ubuntu.json --wait
```

where `build-ubuntu.json` is:

```json
{
  "kind": "image_build",
  "image": {"build": {"context": "stored:ubuntu-26.04.tar", "build_file": "Dockerfile"}},
  "timeout_seconds": 3600
}
```

## Job scripts

`images/job-scripts` holds what runs inside a job container, one script per
kind of job. Every image copies them in.

| Script | Job |
|---|---|
| `core_workspace.py` | Builds a workspace from source and tests it |
| `package_build.py` | Builds one ROS package as a package of the target: Debian packages in the Ubuntu image, RPM packages in the AlmaLinux image |
| `release.py` | The release check, which looks at every release and every tool in a rosdistro and builds nothing, and the source archive and tool archive jobs, which make the tarball that builds of a release or a tool read |
| `tool_build.py` | Builds the Debian packages of a tool: a Python project that is not a ROS package, such as catkin_pkg, as its `stdeb.cfg` describes it. For a tool with a spec, it builds the RPM with `rpmbuild`. For a binary, which cannot be built, it fetches the package files and checks them against their hashes |

A package build takes the source as a tarball and the package's name:

```json
{
  "image": {"build": {"context": "stored:images.tar", "build_file": "ubuntu-26.04/Dockerfile"}},
  "command": ["/opt/ci/bin/python", "/opt/job-scripts/package_build.py"],
  "parameters": {"package": "ament_package", "rosdistro": "rolling"},
  "inputs": [{"name": "source.tar.gz", "url": "https://example.com/ament_package.tar.gz"}],
  "timeout_seconds": 3600
}
```

It leaves the binary packages, the source package, a copy of the rosdep rules
it resolved dependencies from, and `results.json` in the job's outputs. The
same job description builds RPM packages when its `build_file` is
`almalinux-10/Dockerfile`.

The packaging is written during the job: for Debian by
[dyndeb](https://github.com/ros2ci-test-ros-world/dyndeb), and for RPM by
bloom's dynamic RPM generator with the `bloom-rpm-macros` package, as on
build.ros2.org. The top of each script lists its parameters.

The ROS packages a package depends on are installed as packages. The job
names the repositories to take them from, each with the key its index is
signed with:

```json
"parameters": {
  "package": "ament_cmake_core",
  "revision": 2,
  "repositories": [{"url": "http://coordinator:8445/rolling-resolute/building", "key": "-----BEGIN PGP PUBLIC KEY BLOCK-----\n..."}]
}
```

`revision` is the rebuild counter the coordinator handed out for this build;
the package's version ends in it. The job also leaves `repo-metadata.json`,
which describes each package it built the way the distribution's own tools
do (`dpkg-deb`, `createrepo_c`). The coordinator checks that description
when the build is published, and writes the repository's index from it.

A build reads its source from the coordinator's source archive, named by the
tarball's hash, and is told the releases of the distribution, which is how
rosdep knows which keys are ROS packages:

```json
"parameters": {
  "package": "ament_cmake_core",
  "distribution": [{"repository": "ament_cmake", "url": "https://...", "version": "2.9.3", "tag": "2.9.3", "packages": ["ament_cmake_core", "..."]}]
},
"inputs": [{"name": "source.tar.gz", "url": "archive:4b44be6b..."}]
```

`tool_packages` in a target's job parameters names the tool packages a build
installs first, from the same repository:
`"tool_packages": ["python3-colcon-common-extensions", "python3-rosdep", ...]`.
The release check and the source archive job take the parameter too, with
`repository_url` beside their job in the reconciler's settings to say where
from.

A job description that a person writes names the repository by its address
alone. The coordinator adds its own key to a repository that has none when
the job is submitted:

```json
"parameters": {
  "repositories": [{"url": "http://coordinator:8445/rolling-resolute/testing"}],
  "tool_packages": ["python3-colcon-common-extensions", "python3-vcstool", "python3-rosdep"]
}
```

`jobs/workspace.json` is such a description: it builds and tests a workspace
from a repos file on the Ubuntu image, with colcon, vcstool and rosdep
installed from the testing stage when the job starts. `ci-admin submit --pool
<pool> --os linux --arch amd64 --job jobs/workspace.json` runs it. On RHEL
those tools are the distribution's own and are in the image.

## Releases

`jobs/release-check.json` and `jobs/source-archive.json` describe the two jobs
a release goes through before anything is built. Both name the repository
their tools come from, catkin_pkg and rosdep, in the same way. `ci-admin release` runs them
for a rosdistro commit and adds their parameters:

```
ci-admin release --rosdistro-url https://raw.githubusercontent.com/ros2ci-test-ros-world/rosdistro \
    --commit <commit> --check-job jobs/release-check.json --archive-job jobs/source-archive.json
```

- **The release check** reads every release entry. For each one the archive
  does not hold, it finds the commit the tag names, reads every `package.xml`
  at the tag, and resolves every rosdep key on every platform the
  distribution names. It runs nothing from the source. A problem with any
  release fails the check, and then nothing is archived.
- **The source archive job** fetches one release at that commit and makes
  its tarball with `git archive`. The same commit always gives the same
  tarball.
- **A release that is archived stays as it is.** The check only looks at its
  tag again, and reports a tag that now names another commit, or is gone.
  Its list of packages to skip may still change: the release is then read
  again at the archived commit. Another source repository or tag for an
  archived version is a problem.

## The reconciler's settings

`reconciler/home-lab.json` is what the coordinator's reconciler is given with
`ci-admin reconcile-config`: the rosdistro repository and branch to follow,
the release check and source archive jobs, the job that builds tool
packages, and one entry for each target.

A target names the repository it publishes into, where job containers reach
that repository, the platform rosdep resolves keys for, the package names a
build may publish, and the job that builds a package. Two settings are worth
knowing:

- `tests` says whether builds for the target run the packages' tests. It is
  off for both targets for now. With it on, a failed test fails the build,
  and several core packages fail tests that pass in a workspace build,
  because of where a packaging tool builds and runs them. With it off, a
  package also does not wait for what only its tests depend on.
- `skip_keys` lists rosdep keys that builds for the target leave out. The
  RHEL target skips `pydocstyle`, which has no RPM on RHEL 10.

## License

Apache-2.0. See [LICENSE](LICENSE).
