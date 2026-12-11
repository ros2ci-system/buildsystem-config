# Copyright 2026 The ros2ci authors
# SPDX-License-Identifier: Apache-2.0

"""
The two jobs a release goes through before anything is built.

Both run inside a job container and follow the worker's contract, as the
other job scripts do: parameters in ``params.json``, results in
``out/results.json``, exit code 0 for success, 75 for a problem that is
not the release's own, anything else for a failure.

Neither runs anything from the repositories it reads. They fetch a tag,
read the ``package.xml`` files in it, and look rosdep keys up.

**The release check** (``"job": "release_check"``) looks at every release
in a rosdistro and says whether it can be built. It builds nothing. For
each release:

1. the tag exists in the source repository and names a commit,
2. every ``package.xml`` at the tag is valid and has the release's
   version,
3. every rosdep key the packages name resolves on every target that
   requires it: to another released package, or through the rosdep rules.

A release that is already in the source archive is not fetched again.
Only its tag is looked at: if it names another commit than the one that
was archived, the tag has moved, and that is reported.

**The source archive job** (``"job": "source_archive"``) fetches one
release at the commit the check found and makes the tarball that every
build of that release will read: ``out/source.tar.gz``, with
``out/record.json`` beside it saying what it is.

A release entry in the distribution file::

    ament_cmake:
      release:
        url: https://github.com/ament/ament_cmake.git
        version: 2.9.3
        tags:
          release: '{version}'
        skip:
        - ament_cmake_some_test_package
        build:
          ament_cmake_core:
            cmake_args: [-DSOME_OPTION=ON]
            rpm:
              compiler_flags: ['-Wp,-U_FORTIFY_SOURCE']

``url`` is the source repository. ``version`` is the version every
package in it has. ``tags.release`` says how the tag is named; without
it the tag is the version. ``skip`` names packages that are not
released. The packages are not listed: they are found in the source.

``build`` says how the build of a package differs from the build every
package gets, by package name. ``cmake_args`` are arguments given to
CMake after all others; ``compiler_flags`` are flags given to the C and
C++ compilers after the platform's own. Either may also stand under
``deb`` or ``rpm``, and is then added for packages of that format only.
Each option is one word that starts with a dash. Under ``rpm`` there may
also be ``undefine_macros``, the names of RPM macros that are undefined
before the build, such as ``_annotated_build``, and
``allow_absolute_rpath: true``, for a package whose programs or
libraries are installed with an absolute run path, which the check of
an RPM build otherwise refuses.

``run_with_one_of`` is for a package that depends on a group. Such a
package is built and run with every member of the group that is built
for a target. ``run_with_one_of`` names groups of which one member is
enough where the package runs, each with the member that is preferred::

        build:
          rmw_implementation:
            run_with_one_of:
              rmw_implementation_packages: rmw_fastrtps_cpp

The package is still built with every member. This is all there is: a
release cannot carry a patch.

**Tool packages.** Beside the ROS releases a rosdistro may have a file
of tool packages, ``tools.yaml`` at its top: the Python packages the
builds and the built packages need that are not ROS packages and belong
to no ROS distribution, such as catkin_pkg and the parts of colcon::

    tools:
      catkin_pkg:
        url: https://github.com/ros-infrastructure/catkin_pkg.git
        version: 1.1.1
        tags:
          release: '{version}'

``url``, ``version`` and ``tags.release`` are as for a ROS release. The
project says how it is packaged in the ``stdeb.cfg`` beside its
``setup.py``, as the real packages' release tool reads it: each section
is one package, ``python3-`` and the section's name, with the version
``<version>-<Debian-Version>``. ``debian_version`` in the entry stands in
place of the file's ``Debian-Version``, and ``upstream_version_suffix`` in
place of its ``Upstream-Version-Suffix``, which follows the project's
version: for a package that has to be made again from the same source, or
that has to rank above a package of the same name and version that a
distribution has of its own. A tool package is built once, for every
target, and carries nothing of a target in its version.

A tool whose package is an RPM names a spec file in place of all that,
as a path in the rosdistro::

      bloom:
        url: https://github.com/ros-infrastructure/bloom.git
        version: 0.14.4
        rpm:
          spec: tools/bloom-rpm-macros.spec

The project's own repository has no packaging for an RPM, so the spec is
kept beside the tools file. It is an ordinary spec for one package for
every architecture (``BuildArch: noarch``): its ``Name`` is the
package's, its ``Version`` is the entry's, and its ``Release`` is the
rest of the package's version, with ``%{?dist}`` at its end if the
package is to carry the suffix of the repository it is published in. It
has one source, which is the project at the tag. Such a tool is built
for the targets with RPM packages, and the others for those with Debian
packages. A change to the spec needs a new ``Release``.

**The tools check** (``"job": "tools_check"``) looks at each tool as the
release check looks at a release: the tag
names a commit, and at the tag the project has a ``setup.py`` and a
``stdeb.cfg`` from which its packages and their versions can be told, or
the rosdistro has the spec. It reports them under ``tools``. It is a job of
its own because the release check runs with tools that are tool packages
themselves: the tools check needs none of them, so it can run, and the
tools can be built, before there is anything for the release check to
run with. **The tool archive job**
(``"job": "tool_archive"``) makes the tarball of one tool, as the source
archive job does for a release.

**Binaries.** The same file may list packages that cannot be built,
because their source is not public, under ``binaries``::

    binaries:
      rti-connext-dds-7.7.0:
        version: 7.7.0.0
        packages:
        - url: http://repo.example/pool/rti-connext-dds-7.7.0-lib_7.7.0.0-1_amd64.deb
          sha256: 0f...

``version`` names this set of files. Each package is a Debian package
file at an address, with the SHA-256 it must have; its name, version
and architecture are those in its file name, as Debian writes one. The
files are fetched once, checked against their hashes, and published
unchanged. The tools check fetches nothing: it sees that each entry
is written properly and reports the entries under ``binaries``.

Parameters of the release check:

``rosdistro``
    The ROS distribution. Default ``rolling``.
``rosdistro_url``
    The base URL of the rosdistro to check: where its ``index-v4.yaml``
    is. It should name a commit.
``rosdep_rules``
    The rosdep rule files, as paths under ``rosdistro_url``.
``archived``
    What the source archive already holds: a list of objects with
    ``repository``, ``version``, ``url``, ``tag``, ``commit``, ``packages``
    and ``skipped``. A package among ``packages`` has ``build`` if its
    build is not the usual one.
``repositories``, ``tool_packages``
    Where the tools this job runs with come from, and which packages
    they are: catkin_pkg and rosdep. As for a package build. The source
    archive job takes them too.
``targets``
    The targets to resolve keys for: a list of objects with ``os``,
    ``version``, ``required`` and ``skip_keys``, the keys that builds for
    the target are told to leave out. Default: every platform the
    distribution file names, all required.

Parameters of the tools check: ``rosdistro_url``, and

``tools_file``
    The file of tool packages, as a path under ``rosdistro_url``. Default
    ``tools.yaml``. A rosdistro without the file has no tool packages.
``archived_tools``
    The tools the source archive already holds: a list of objects with
    ``name``, ``version``, ``url``, ``tag``, ``commit``, ``packages``,
    ``debian_version`` and ``upstream_version_suffix``, and ``spec`` for
    one with a spec.

Parameters of the source archive job: ``rosdistro``, ``rosdistro_url``,
and ``repository``, ``url``, ``version``, ``tag``, ``commit``,
``skip`` and ``build`` as the release check reported them.

Parameters of the tool archive job: ``name``, ``url``, ``version``,
``tag``, ``commit``, ``debian_version``, ``upstream_version_suffix`` and
``spec``, the text of the spec, as the release check reported them.
"""

import configparser
import hashlib
import json
import os
import re
import shutil
import sys
import urllib.error
import urllib.request

from core_workspace import DEFAULT_ROSDISTRO_URL, DEFAULT_RULES
from core_workspace import EXIT_FAILED, EXIT_INFRASTRUCTURE, EXIT_OK
from core_workspace import Failure, JOB_DIR, OUT_DIR
from core_workspace import check_job_tools, prepare_system
from core_workspace import retry, run, section
from package_build import ROSDEP_CACHE_DIR, ROSDEP_SOURCES_DIR, write_local_rosdistro

WORK = '/ws'

# Directories with one of these files are left out, as colcon leaves
# them out of a workspace.
IGNORE_MARKERS = ('COLCON_IGNORE', 'AMENT_IGNORE', 'CATKIN_IGNORE')

NAME = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_-]*$')
VERSION = re.compile(r'^[0-9][0-9A-Za-z.+~]*$')
# Only https, and nothing git would read as an option or as another
# transport.
URL = re.compile(r'^https://[A-Za-z0-9][A-Za-z0-9._~/-]*$')
TAG = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._/+-]*$')
# An argument for CMake or a flag for the compilers. It ends up in a
# makefile and in a spec file, each of which runs a shell: it is one
# word, with nothing in it that any of the three reads as more.
OPTION = re.compile(r'^-[A-Za-z0-9_][A-Za-z0-9_.:=+/,@-]*$')
# The name of an RPM macro.
MACRO = re.compile(r'^[A-Za-z_][A-Za-z0-9_]{2,63}$')
# The package formats a build setting can be for, the settings there are
# for every format, and those that only one format has. Each setting is
# a list of words, and says what a word of it looks like.
FORMATS = ('deb', 'rpm')
SETTINGS = {'cmake_args': OPTION, 'compiler_flags': OPTION}
SETTINGS_OF = {'deb': {}, 'rpm': {'undefine_macros': MACRO}}
# The settings that are true or false, which only one format has.
SWITCHES_OF = {'deb': (), 'rpm': ('allow_absolute_rpath',)}
# The setting that is not a list of words: groups, each with a member.
ONE_OF = 'run_with_one_of'
COMMIT = re.compile(r'^[0-9a-f]{40}([0-9a-f]{24})?$')

# The part of a Debian version after the dash, as a tool's entry or its
# stdeb.cfg gives it, and a part put before or after the project's own.
DEBIAN_VERSION = re.compile(r'^[0-9A-Za-z.+~]{1,32}$')
VERSION_PART = re.compile(r'^[0-9A-Za-z.+~]{0,32}$')
# A Debian package name, as a dependency names one.
DEBIAN_NAME = re.compile(r'^[a-z0-9][a-z0-9+.-]+$')
DEFAULT_TOOLS_FILE = 'tools.yaml'
# What a tool's entry may say in place of its stdeb.cfg.
TOOL_OVERRIDES = ('debian_version', 'upstream_version_suffix')
# A spec file, as a path under the rosdistro, and how large one may be.
SPEC_PATH = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._/-]*\.spec$')
MAX_SPEC = 32 * 1024
# The part of an RPM's version after the dash, as a spec states it.
RPM_RELEASE = re.compile(r'^([0-9A-Za-z.+~]{1,32})(%\{\?dist\})?$')
# The address of a file that is checked against a hash after it is
# fetched, so http will do, and a Debian package's file name.
FILE_URL = re.compile(r'^https?://[A-Za-z0-9][A-Za-z0-9.-]*(:[0-9]+)?(/[A-Za-z0-9._~+-]+)+$')
DEB_FILE = re.compile(r'^([a-z0-9][a-z0-9+.-]+)_([0-9][0-9A-Za-z.+~-]{0,63})_([a-z0-9]+)\.deb$')
SHA256 = re.compile(r'^[0-9a-f]{64}$')
# The architectures a binary may be for: the one the tools are built on.
BINARY_ARCHITECTURES = ('all', 'amd64')

GIT_ENV = dict(os.environ, GIT_TERMINAL_PROMPT='0', GIT_CONFIG_NOSYSTEM='1')


def fetch_text(url):
    """A small text file from the rosdistro."""
    for attempt in (1, 2, 3):
        try:
            with urllib.request.urlopen(url, timeout=60) as response:
                return response.read().decode()
        except urllib.error.HTTPError as e:
            raise Failure('bad_rosdistro', '%s: %s' % (url, e), EXIT_FAILED)
        except OSError as e:
            if attempt == 3:
                raise Failure('rosdistro_unreachable', '%s: %s' % (url, e), EXIT_INFRASTRUCTURE)


def git_output(arguments, cwd=None):
    """What a git command prints, or None if it failed."""
    import subprocess
    result = subprocess.run(['git'] + arguments, cwd=cwd, env=GIT_ENV, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, errors='replace')
    if result.returncode != 0:
        sys.stdout.write(result.stderr)
        return None
    return result.stdout


def tag_commit(url, tag):
    """
    The commit a tag names in a remote repository.

    Returns (commit, problem). An annotated tag names a tag object; the
    commit behind it is what counts.
    """
    for attempt in (1, 2, 3):
        output = git_output(['ls-remote', url, 'refs/tags/' + tag, 'refs/tags/' + tag + '^{}'])
        if output is not None:
            break
    else:
        return None, 'the repository %s cannot be read' % url
    found = dict(reversed(line.split('\t')) for line in output.splitlines() if '\t' in line)
    commit = found.get('refs/tags/%s^{}' % tag) or found.get('refs/tags/' + tag)
    if not commit:
        return None, 'there is no tag %s in %s' % (tag, url)
    return commit, None


def fetch_tag(url, tag, commit, directory):
    """
    Check out the tag into a new directory. Returns a problem, or None.

    Only the one commit is fetched. If the tag no longer names the commit
    that was expected, nothing is checked out.
    """
    os.makedirs(directory)
    if git_output(['init', '-q', directory]) is None:
        return 'git could not make a repository'
    if retry(3, ['git', '-C', directory, 'fetch', '-q', '--depth', '1', '--no-tags', url, 'refs/tags/' + tag],
             env=GIT_ENV) != 0:
        return 'tag %s could not be fetched from %s' % (tag, url)
    fetched = (git_output(['rev-parse', 'FETCH_HEAD^{commit}'], cwd=directory) or '').strip()
    if fetched != commit:
        return 'tag %s names commit %s, not %s: it has moved' % (tag, fetched, commit)
    if git_output(['-c', 'advice.detachedHead=false', 'checkout', '-q', '--detach', commit], cwd=directory) is None:
        return 'commit %s could not be checked out' % commit
    return None


def find_packages(directory):
    """
    The packages in a source tree: (found, problems).

    Each found package is a dict with its name, path, version and build
    type, and under ``parsed`` what catkin_pkg read. A manifest that is
    not valid is a problem.
    """
    from catkin_pkg.package import InvalidPackage, parse_package

    found, problems = [], []
    for where, subdirectories, files in os.walk(directory):
        subdirectories[:] = sorted(name for name in subdirectories if name != '.git')
        if any(marker in files for marker in IGNORE_MARKERS):
            subdirectories[:] = []
            continue
        if 'package.xml' not in files:
            continue
        # A package does not hold other packages.
        subdirectories[:] = []
        path = os.path.relpath(where, directory)
        try:
            parsed = parse_package(os.path.join(where, 'package.xml'))
            # Groups are resolved, so a package does not also get the
            # dependencies its manifest lists for tools that cannot.
            parsed.evaluate_conditions({'ROS_VERSION': '2', 'ROS_PYTHON_VERSION': '3',
                                        'ROS_DISTRO': os.environ.get('ROS_DISTRO', ''),
                                        'DISABLE_GROUPS_WORKAROUND': '1'})
            parsed.validate()
        except (InvalidPackage, ValueError, OSError) as e:
            problems.append('%s/package.xml is not valid: %s' % (path, ' '.join(str(e).split())))
            continue
        found.append({'name': parsed.name, 'path': path, 'version': parsed.version,
                      'build_type': parsed.get_build_type(), 'depends': dependency_keys(parsed),
                      'test_depends': test_only_keys(parsed),
                      'groups': sorted(group.name for group in parsed.member_of_groups
                                       if group.evaluated_condition is not False),
                      # The groups it depends on: it is built and run with
                      # whichever members of each are built for a target.
                      'group_depends': sorted({group.name for group in parsed.group_depends
                                               if group.evaluated_condition is not False}),
                      'parsed': parsed})
    return found, problems


def described(package):
    """A found package without what only this script can use."""
    return {key: value for key, value in package.items() if key != 'parsed'}


def read_build(build):
    """
    The ``build`` of a release entry: (settings, problem).

    The settings are by package name and then by package format, with what
    was said for every format added to each: ``{package: {format:
    {setting: [options]}}}``, and ``run_with_one_of`` a dict of groups to
    members. Nothing that is empty is kept, so two entries that mean the
    same build give the same settings.
    """
    if not isinstance(build, dict):
        return None, '"build" must name packages, each with its settings'
    settings = {}
    for package, said in sorted(build.items()):
        if not isinstance(package, str) or not NAME.match(package) or not isinstance(said, dict):
            return None, '"build" must name packages, each with its settings'

        def words(holder, allowed, where, switches=()):
            found = {}
            for key, value in holder.items():
                if key in FORMATS and holder is said:
                    continue
                if key == ONE_OF:
                    if not isinstance(value, dict) or not all(
                            isinstance(name, str) and NAME.match(name) for pair in value.items() for name in pair):
                        raise ValueError('"%s" of %s must name groups, each with the member that is preferred'
                                         % (key, package))
                    found[key] = value
                    continue
                if key in switches:
                    if not isinstance(value, bool):
                        raise ValueError('"%s" of %s must be true or false' % (key, package))
                    found[key] = value
                    continue
                if key not in allowed:
                    raise ValueError('"build" of %s has %s%s, which is not a setting there; the settings are %s' % (
                        package, where, key, ', '.join(sorted(list(allowed) + list(switches) + [ONE_OF]))))
                if not isinstance(value, list) or not all(
                        isinstance(word, str) and allowed[key].match(word) for word in value):
                    raise ValueError('"%s" of %s must be a list of %s' % (
                        key, package, 'macro names' if allowed[key] is MACRO
                        else 'options, each one word that starts with a dash'))
                found[key] = value
            return found

        try:
            common = words(said, SETTINGS, '')
            for name in FORMATS:
                section_ = said.get(name, {})
                if not isinstance(section_, dict):
                    raise ValueError('"%s" in the "build" of %s must hold settings' % (name, package))
                allowed = dict(SETTINGS, **SETTINGS_OF[name])
                own = words(section_, allowed, name + ': ', SWITCHES_OF[name])
                merged = {key: common.get(key, []) + own.get(key, []) for key in sorted(allowed)}
                # What is said for one format stands over what is said for all.
                merged[ONE_OF] = dict(sorted(dict(common.get(ONE_OF, {}), **own.get(ONE_OF, {})).items()))
                merged.update((key, own.get(key, False)) for key in SWITCHES_OF[name])
                merged = {key: value for key, value in merged.items() if value}
                if merged:
                    settings.setdefault(package, {})[name] = merged
        except ValueError as e:
            return None, str(e)
    return settings, None


def read_release(name, entry):
    """
    One release entry of the distribution file: (release, problem).
    """
    release = entry.get('release')
    if not isinstance(release, dict):
        return None, None
    if not NAME.match(str(name)):
        return None, 'the repository name is not usable'
    url, version = release.get('url'), str(release.get('version', ''))
    if not isinstance(url, str) or not URL.match(url):
        return None, 'the release needs a "url": the https address of the source repository'
    if not VERSION.match(version):
        return None, 'the release needs a "version" such as 1.2.3, not %r' % version
    template = (release.get('tags') or {}).get('release', '{version}')
    if not isinstance(template, str) or '{version}' not in template:
        return None, '"tags: release:" must be a tag name with {version} in it'
    tag = template.replace('{version}', version)
    if not TAG.match(tag) or '..' in tag:
        return None, 'the tag %r is not usable' % tag
    skip = release.get('skip', [])
    if not isinstance(skip, list) or not all(isinstance(item, str) and NAME.match(item) for item in skip):
        return None, '"skip" must be a list of package names'
    listed = release.get('packages')
    if listed is not None and (not isinstance(listed, list) or not all(isinstance(item, str) for item in listed)):
        return None, '"packages" must be a list of package names'
    build, message = read_build(release.get('build', {}))
    if message:
        return None, message
    return {'repository': name, 'url': url, 'version': version, 'tag': tag, 'skip': sorted(skip),
            'listed': listed, 'build': build}, None


def with_build(kept, build):
    """
    The descriptions of a release's packages, each with its build settings
    if it has any, and what is wrong with the settings: (packages, problems
    as (message, package)).
    """
    problems = []
    names = {package['name']: package for package in kept}
    for name, by_format in sorted(build.items()):
        if name not in names:
            problems.append(('it has build settings, but the release has no such package', name))
        elif names[name]['build_type'] not in ('cmake', 'ament_cmake') and any(
                'cmake_args' in settings for settings in by_format.values()):
            problems.append(('it has arguments for CMake, and it is not built with CMake', name))
        else:
            for group in sorted({group for settings in by_format.values() for group in settings.get(ONE_OF, {})}
                                - set(names[name]['group_depends'])):
                problems.append(('one member of the group %s is said to be enough for it, and it does not '
                                 'depend on that group' % group, name))
    packages = []
    for package in kept:
        one = described(package)
        if package['name'] in build:
            one['build'] = build[package['name']]
        packages.append(one)
    return packages, problems


def load_distribution(rosdistro_url, rosdistro):
    """The distribution file of a rosdistro, parsed, its URL, and its index entry."""
    import yaml

    try:
        index = yaml.safe_load(fetch_text(rosdistro_url + '/index-v4.yaml'))
        entry = index['distributions'][rosdistro]
        url = rosdistro_url + '/' + entry['distribution'][0]
        distribution = yaml.safe_load(fetch_text(url))
        if not isinstance(distribution.get('repositories'), dict):
            raise ValueError('it has no "repositories"')
    except (yaml.YAMLError, KeyError, IndexError, TypeError, AttributeError, ValueError) as e:
        raise Failure('bad_rosdistro', 'the rosdistro cannot be read: %s' % e, EXIT_FAILED)
    return distribution, url, entry


def fetch_rules(rosdistro_url, rosdistro, rules, env):
    """Fetch the rosdep rules the keys are resolved from."""
    os.makedirs(ROSDEP_SOURCES_DIR, exist_ok=True)
    for name in os.listdir(ROSDEP_SOURCES_DIR):
        os.remove(os.path.join(ROSDEP_SOURCES_DIR, name))
    shutil.rmtree(ROSDEP_CACHE_DIR, ignore_errors=True)
    with open(os.path.join(ROSDEP_SOURCES_DIR, '20-default.list'), 'w') as f:
        for rule in rules:
            f.write('yaml %s/%s\n' % (rosdistro_url, rule))
    if retry(3, ['rosdep', 'update', '--rosdistro', rosdistro], env=env) != 0:
        raise Failure('rosdep_update_failed', 'the rosdep rules could not be fetched', EXIT_INFRASTRUCTURE)


class Target:
    """Answers whether a rosdep key has a package on one platform."""

    def __init__(self, rosdistro, os_name, os_version, required, skip_keys=()):
        from rosdep2 import create_default_installer_context
        from rosdep2.catkin_support import get_catkin_view

        self.os_name, self.os_version, self.required = os_name, str(os_version), required
        self.label = '%s %s' % (os_name, os_version)
        self.skip_keys = set(skip_keys)
        context = create_default_installer_context()
        self.installer_keys = context.get_os_installer_keys(os_name)
        self.default_installer_key = context.get_default_os_installer_key(os_name)
        self.view = get_catkin_view(rosdistro, os_name, self.os_version, update=False)

    def problem_with(self, key):
        """Why the key does not resolve here, or None if it does."""
        from rosdep2 import ResolutionError

        if key in self.skip_keys:
            return None
        try:
            definition = self.view.lookup(key)
        except KeyError:
            return 'there is no rosdep rule for it'
        try:
            installer_key, _ = definition.get_rule_for_platform(
                self.os_name, self.os_version, self.installer_keys, self.default_installer_key)
        except ResolutionError:
            return 'its rosdep rule has nothing for this platform'
        if installer_key != self.default_installer_key:
            return 'it is installed through %s, which a package cannot depend on' % installer_key
        return None


# Every package depends on ros_workspace without saying so, except the
# packages ros_workspace is itself built from. The packaging adds that
# dependency, so the order of builds has to know it too.
WITHOUT_ROS_WORKSPACE = ('ament_cmake_core', 'ament_package', 'ros_workspace')


def dependency_keys(parsed):
    """
    Every rosdep key a package needs to be built and to run: the ones it
    names, and ros_workspace.
    """
    keys = set() if parsed.name in WITHOUT_ROS_WORKSPACE else {'ros_workspace'}
    for dependencies in (parsed.build_depends, parsed.buildtool_depends, parsed.build_export_depends,
                         parsed.buildtool_export_depends, parsed.exec_depends):
        keys.update(d.name for d in dependencies if d.evaluated_condition is not False)
    return sorted(keys)


def test_only_keys(parsed):
    """The rosdep keys a package needs for its tests and for nothing else."""
    keys = {d.name for d in parsed.test_depends if d.evaluated_condition is not False}
    return sorted(keys - set(dependency_keys(parsed)))


def fetch_optional(url):
    """A small text file from the rosdistro, or None if it has no such file."""
    for attempt in (1, 2, 3):
        try:
            with urllib.request.urlopen(url, timeout=60) as response:
                return response.read().decode()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise Failure('bad_rosdistro', '%s: %s' % (url, e), EXIT_FAILED)
        except OSError as e:
            if attempt == 3:
                raise Failure('rosdistro_unreachable', '%s: %s' % (url, e), EXIT_INFRASTRUCTURE)


def load_tools(rosdistro_url, tools_file):
    """The tool entries of a rosdistro, by name; none if it has no file of them."""
    import yaml

    if not isinstance(tools_file, str) or not re.match(r'^[A-Za-z0-9][A-Za-z0-9._/-]*$', tools_file) \
            or '..' in tools_file:
        raise Failure('bad_parameters', '"tools_file" must be a path under the rosdistro', EXIT_FAILED)
    text = fetch_optional(rosdistro_url + '/' + tools_file)
    if text is None:
        return None
    try:
        loaded = yaml.safe_load(text)
        tools = loaded.get('tools', {}) if isinstance(loaded, dict) else None
        binaries = loaded.get('binaries', {}) if isinstance(loaded, dict) else None
        if not isinstance(tools, dict) or not isinstance(binaries, dict) or set(loaded) - {'tools', 'binaries'}:
            raise ValueError('it must hold "tools" and "binaries", each by name, and nothing else')
    except (yaml.YAMLError, ValueError) as e:
        raise Failure('bad_rosdistro', '%s cannot be read: %s' % (tools_file, e), EXIT_FAILED)
    return tools, binaries


def read_binary(name, entry):
    """One entry of the binaries of the tools file: (binary, problem)."""
    if not NAME.match(str(name)) or str(name) != str(name).lower():
        return None, 'the name is not usable: letters in lower case, digits, dashes and underscores'
    if not isinstance(entry, dict) or set(entry) - {'version', 'packages'}:
        return None, 'a binary has "version" and "packages", and nothing else'
    version = str(entry.get('version', ''))
    if not VERSION.match(version):
        return None, 'the binary needs a "version" such as 1.2.3, not %r' % version
    listed = entry.get('packages')
    if not isinstance(listed, list) or not listed:
        return None, 'the binary needs "packages": each a package file, with its "url" and "sha256"'
    packages = []
    for one in listed:
        if not isinstance(one, dict) or set(one) != {'url', 'sha256'} or not isinstance(one['url'], str) \
                or not FILE_URL.match(one['url']) or not SHA256.match(str(one['sha256'])):
            return None, 'each package of a binary has a "url", an http or https address, and a "sha256", ' \
                         'and nothing else'
        file_name = DEB_FILE.match(one['url'].rsplit('/', 1)[1])
        if not file_name:
            return None, '%s is not the address of a Debian package file' % one['url']
        if file_name.group(3) not in BINARY_ARCHITECTURES:
            return None, '%s is for %s, and a binary can be for %s' % (
                one['url'].rsplit('/', 1)[1], file_name.group(3), ' or '.join(BINARY_ARCHITECTURES))
        packages.append({'name': file_name.group(1), 'version': file_name.group(2),
                         'architecture': file_name.group(3), 'url': one['url'], 'sha256': one['sha256']})
    names = [package['name'] for package in packages]
    if len(set(names)) != len(names):
        return None, 'the binary lists a package more than once'
    return {'name': str(name), 'version': version, 'packages': sorted(packages, key=lambda p: p['name'])}, None


def read_tool(name, entry):
    """One entry of the tools file: (tool, problem)."""
    if not NAME.match(str(name)) or str(name) != str(name).lower():
        return None, 'the name is not usable: letters in lower case, digits, dashes and underscores'
    if not isinstance(entry, dict) or set(entry) - {'url', 'version', 'tags', 'rpm'} - set(TOOL_OVERRIDES):
        return None, 'a tool has "url", "version", "tags", "debian_version", "upstream_version_suffix" ' \
                     'and "rpm", and nothing else'
    url, version = entry.get('url'), str(entry.get('version', ''))
    if not isinstance(url, str) or not URL.match(url):
        return None, 'the tool needs a "url": the https address of the source repository'
    if not VERSION.match(version):
        return None, 'the tool needs a "version" such as 1.2.3, not %r' % version
    tags = entry.get('tags') or {}
    template = tags.get('release', '{version}') if isinstance(tags, dict) else None
    if not isinstance(template, str) or '{version}' not in template:
        return None, '"tags: release:" must be a tag name with {version} in it'
    tag = template.replace('{version}', version)
    if not TAG.match(tag) or '..' in tag:
        return None, 'the tag %r is not usable' % tag
    overrides = {}
    for override in TOOL_OVERRIDES:
        value = entry.get(override)
        if value is not None:
            value = str(value)
            if not DEBIAN_VERSION.match(value):
                return None, '"%s" must be a part of a Debian version, such as 100 or +upstream' % override
        overrides[override] = value
    # A tool whose package is an RPM names its spec.
    spec_path = None
    if 'rpm' in entry:
        rpm = entry['rpm']
        spec_path = rpm.get('spec') if isinstance(rpm, dict) and set(rpm) == {'spec'} else None
        if not isinstance(spec_path, str) or not SPEC_PATH.match(spec_path) or '..' in spec_path:
            return None, '"rpm" must name a spec file of the rosdistro, as "spec: tools/<name>.spec"'
        if any(value is not None for value in overrides.values()):
            return None, 'a tool with a spec has its version from the spec, not from "%s"' % '" or "'.join(
                TOOL_OVERRIDES)
    return dict({'name': str(name), 'url': url, 'version': version, 'tag': tag, 'spec_path': spec_path,
                 'spec': None}, **overrides), None


def spec_package(tool):
    """
    The package a tool's spec makes, told from its text without running
    anything: (packages, problems). A spec is for one package for every
    architecture, with the tool's version.
    """
    text = tool['spec']
    if not isinstance(text, str) or not text.strip() or len(text.encode()) > MAX_SPEC \
            or any(ord(c) < 32 and c not in '\n\t' for c in text):
        return [], ['the spec is not text of at most %d bytes' % MAX_SPEC]
    tags, problems = {}, []
    for line in text.splitlines():
        found = re.match(r'^(Name|Version|Release|BuildArch|Source[0-9]*)\s*:\s*(.*?)\s*$', line, re.I)
        if found:
            tag = 'source' if found.group(1).lower().startswith('source') else found.group(1).lower()
            tags.setdefault(tag, []).append(found.group(2))
        if re.match(r'^%package(\s|$)', line):
            problems.append('the spec makes more than one package')
    one = {tag: values[0] if len(values) == 1 else None for tag, values in tags.items()}
    name, release = one.get('name') or '', RPM_RELEASE.match(one.get('release') or '')
    if not DEBIAN_NAME.match(name):
        problems.append('the spec needs one "Name:", the name of the package in lower case')
    if one.get('version') != tool['version']:
        problems.append('the spec needs "Version: %s", as its entry says' % tool['version'])
    if not release:
        problems.append('the spec needs one "Release:", such as 1%{?dist}')
    if one.get('buildarch') != 'noarch':
        problems.append('the spec needs "BuildArch: noarch": a tool package is for every architecture')
    if not one.get('source'):
        problems.append('the spec needs one source, which is the project at its tag')
    if not re.search(r'^%files\s*$', text, re.M):
        problems.append('the spec needs a "%files" for its package')
    if problems:
        return [], sorted(set(problems))
    return [{'name': name, 'section': 'spec', 'version': '%s-%s' % (tool['version'], release.group(1)),
             'depends': [], 'dist': bool(release.group(2))}], []


def tool_packages(directory, tool):
    """
    The packages a tool's source makes, told from its stdeb.cfg without
    running anything of it: (packages, problems). Each package has its
    name, its whole version, the section it is from, and the packages it
    says it needs, where it runs or to be built. A tool with a spec
    has the one package of the spec.
    """
    if tool.get('spec') is not None:
        return spec_package(tool)
    for needed in ('setup.py', 'stdeb.cfg'):
        if not os.path.isfile(os.path.join(directory, needed)):
            return [], ['the source has no %s at its top' % needed]
    # Patches for the packaging are the project's to bring, as several
    # parts of colcon do. Anything else would be packaging of its own.
    debian = os.path.join(directory, 'debian')
    if os.path.lexists(debian) and (os.path.islink(debian) or not os.path.isdir(debian)
                                    or sorted(os.listdir(debian)) != ['patches']):
        return [], ['the source has a debian directory of its own, with more than patches']
    config = configparser.RawConfigParser()
    try:
        with open(os.path.join(directory, 'stdeb.cfg'), errors='replace') as f:
            config.read_file(f)
    except (configparser.Error, OSError) as e:
        return [], ['stdeb.cfg cannot be read: %s' % ' '.join(str(e).split())]
    packages, problems = [], []
    for section_name in config.sections() or [configparser.DEFAULTSECT]:
        def get(option, default=''):
            return config.get(section_name, option, fallback=default).strip()

        if config.has_option(section_name, 'No-Python3'):
            continue
        # A file without sections describes the one project, by its name.
        project = tool['name'] if section_name == configparser.DEFAULTSECT else section_name
        name = 'python3-' + project.lower().replace('_', '-')
        if not DEBIAN_NAME.match(name):
            problems.append('the section %s of stdeb.cfg does not name a package' % section_name)
            continue
        debian_version = tool['debian_version'] or get('Debian-Version', '1')
        prefix = get('Upstream-Version-Prefix')
        suffix = tool['upstream_version_suffix'] or get('Upstream-Version-Suffix')
        forced = get('Forced-Upstream-Version')
        if not DEBIAN_VERSION.match(debian_version) or not VERSION_PART.match(prefix) \
                or not VERSION_PART.match(suffix) or (forced and not VERSION.match(forced)):
            problems.append('the section %s of stdeb.cfg gives a version that cannot be used' % section_name)
            continue
        depends = set()
        for option in ('Depends3', 'Build-Depends'):
            for alternatives in get(option).replace('\n', ' ').split(','):
                for one in alternatives.split('|'):
                    words = one.split()
                    if words and DEBIAN_NAME.match(words[0].split(':')[0]):
                        depends.add(words[0].split(':')[0])
        packages.append({'name': name, 'section': section_name,
                         'version': '%s-%s' % (forced or prefix + tool['version'] + suffix, debian_version),
                         'depends': sorted(depends - {name})})
    names = [package['name'] for package in packages]
    for duplicate in sorted({name for name in names if names.count(name) > 1}):
        problems.append('stdeb.cfg makes the package %s more than once' % duplicate)
    if not packages and not problems:
        problems.append('stdeb.cfg leaves nothing to build for Python 3')
    return packages, problems


def check_tools(params, rosdistro_url, problem):
    """
    Looks at each tool and each binary of the rosdistro: (tools, moved
    tags, binaries). ``problem`` takes what is wrong, as (name, message).
    """
    loaded = load_tools(rosdistro_url, params.get('tools_file', DEFAULT_TOOLS_FILE))
    if loaded is None:
        print('The rosdistro has no file of tool packages.')
        return [], [], []
    entries, binary_entries = loaded
    archived = {(known['name'], known['version']): known for known in params.get('archived_tools', [])}
    tools, moved, made_by = [], [], {}
    for name, entry in sorted(entries.items(), key=lambda item: str(item[0])):
        tool, message = read_tool(name, entry)
        if message:
            problem(str(name), message)
            continue
        if tool['spec_path']:
            tool['spec'] = fetch_optional(rosdistro_url + '/' + tool['spec_path'])
            if tool['spec'] is None:
                problem(name, 'the rosdistro has no %s' % tool['spec_path'])
                continue
        commit, message = tag_commit(tool['url'], tool['tag'])
        record = dict(tool, commit=commit, packages=[], state='failed')
        tools.append(record)
        known = archived.get((name, tool['version']))
        if known and known.get('spec') == tool['spec'] \
                and all(known.get(override) == tool[override] for override in TOOL_OVERRIDES):
            record.update(state='archived', commit=known['commit'], packages=known['packages'])
            for what, was, now in (('url', known.get('url'), tool['url']), ('tag', known.get('tag'), tool['tag'])):
                if was is not None and was != now:
                    problem(name, 'version %s is already archived with another %s; a change to a tool needs '
                                  'a new version' % (tool['version'], what))
            if commit != known['commit']:
                record['state'] = 'moved'
                moved.append({'tool': name, 'version': tool['version'], 'tag': tool['tag'],
                              'archived_commit': known['commit'], 'commit_now': commit})
                print('MOVED %s: tag %s was archived as %s and now %s' % (
                    name, tool['tag'], known['commit'], 'names ' + commit if commit else 'is gone'), flush=True)
            else:
                print('%s %s: archived, tag unchanged.' % (name, tool['version']))
        else:
            if known and commit != known['commit']:
                message = message or ('how it is versioned changed, so it has to be read again, but tag %s no '
                                      'longer names the archived commit %s' % (tool['tag'], known['commit']))
            directory = os.path.join(WORK, 'check-tool', name)
            message = message or fetch_tag(tool['url'], tool['tag'], commit, directory)
            if message:
                problem(name, message)
                continue
            record['packages'], wrong = tool_packages(directory, tool)
            for message in wrong:
                problem(name, message)
            if not wrong:
                record['state'] = 'new'
            print('%s %s: tag %s is commit %s, %s%s.' % (
                name, tool['version'], tool['tag'], commit,
                ', '.join('%s %s' % (p['name'], p['version']) for p in record['packages']) or 'no packages',
                '' if record['state'] == 'new' else ', with problems'))
        # A package is made by one tool.
        for package in record['packages']:
            other = made_by.setdefault(package['name'], name)
            if other != name:
                problem(name, 'the tool %s makes a package named %s too' % (other, package['name']))
                if record['state'] == 'new':
                    record['state'] = 'failed'
    # The binaries are only read here; nothing of them is fetched.
    binaries = []
    for name, entry in sorted(binary_entries.items(), key=lambda item: str(item[0])):
        binary, message = read_binary(name, entry)
        if message:
            problem(str(name), message)
            continue
        if name in entries:
            problem(name, 'it is the name of a tool and of a binary')
            continue
        for package in binary['packages']:
            other = made_by.setdefault(package['name'], name)
            if other != name:
                problem(name, '%s makes a package named %s too' % (other, package['name']))
        binaries.append(binary)
        print('%s %s: %d package files.' % (name, binary['version'], len(binary['packages'])))
    return tools, moved, binaries


def tool_archive(params):
    tool, message = read_tool(params.get('name'), {
        'url': params.get('url'), 'version': params.get('version'), 'tags': {'release': '{version}'},
        **{override: params[override] for override in TOOL_OVERRIDES if params.get(override) is not None}})
    tag, commit = params.get('tag', ''), params.get('commit', '')
    if tool and params.get('spec') is not None:
        tool['spec'] = params['spec']
    if message or not tool or not TAG.match(tag) or '..' in tag or not COMMIT.match(commit):
        raise Failure('bad_parameters', message or 'the tool is not described properly', EXIT_FAILED)
    name, version = tool['name'], tool['version']

    section('Fetch %s at tag %s' % (name, tag))
    directory = os.path.join(WORK, 'archive-tool', name)
    message = fetch_tag(tool['url'], tag, commit, directory)
    if message:
        raise Failure('fetch_failed', message, EXIT_FAILED)

    section('Read the packaging')
    packages, wrong = tool_packages(directory, tool)
    if wrong:
        raise Failure('bad_source', '; '.join(wrong), EXIT_FAILED)
    for package in packages:
        print('%s %s, from the section %s' % (package['name'], package['version'], package['section']))

    section('Make the tarball')
    tarball = os.path.join(OUT_DIR, 'source.tar.gz')
    size, sha256 = make_tarball(directory, commit, '%s-%s/' % (name, version), tarball)
    record = {'kind': 'tool', 'name': name, 'url': tool['url'], 'version': version, 'tag': tag,
              'commit': commit, 'debian_version': tool['debian_version'],
              'upstream_version_suffix': tool['upstream_version_suffix'], 'sha256': sha256, 'size': size,
              'packages': packages, 'rosdistro_url': params.get('rosdistro_url', '')}
    if tool['spec'] is not None:
        record['spec'] = tool['spec']
    with open(os.path.join(OUT_DIR, 'record.json'), 'w') as f:
        json.dump(record, f, indent=1)
        f.write('\n')
    print('%s: %d bytes, sha256 %s' % (os.path.basename(tarball), size, sha256))
    return dict(record, job='tool_archive'), None


def make_tarball(directory, commit, prefix, tarball):
    """
    The tarball of a commit: (size, sha256).

    git writes the same archive for the same commit: files in order,
    dated by the commit. gzip is told to leave its own date out.
    """
    plain = os.path.join(WORK, 'source.tar')
    code = run(['git', 'archive', '--format=tar', '--prefix=' + prefix, '-o', plain, commit],
               cwd=directory, env=GIT_ENV)
    if code == 0:
        code = run(None, env=GIT_ENV, shell_string='gzip -n -c "%s" > "%s"' % (plain, tarball))
    if code != 0:
        raise Failure('archive_failed', 'the tarball could not be made', EXIT_FAILED)
    digest = hashlib.sha256()
    with open(tarball, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            digest.update(block)
    return os.path.getsize(tarball), digest.hexdigest()


def release_check(params):
    rosdistro = params.get('rosdistro', 'rolling')
    rosdistro_url = params.get('rosdistro_url', DEFAULT_ROSDISTRO_URL).rstrip('/')
    rules = params.get('rosdep_rules', DEFAULT_RULES)
    if not re.match(r'^[a-z][a-z0-9_]*$', rosdistro):
        raise Failure('bad_parameters', '%s is not a valid rosdistro' % rosdistro, EXIT_FAILED)
    archived = {}
    for entry in params.get('archived', []):
        archived[(entry['repository'], entry['version'])] = entry
    os.environ['ROS_DISTRO'] = rosdistro
    env = dict(os.environ, ROS_VERSION='2', ROS_PYTHON_VERSION='3',
               ROSDISTRO_INDEX_URL=rosdistro_url + '/index-v4.yaml', PYTHONUNBUFFERED='1')
    os.environ.update(env)

    problems, releases, moved = [], [], []

    def problem(repository, message, package=None):
        problems.append({'repository': repository, 'package': package, 'message': message})
        print('PROBLEM %s%s: %s' % (repository, ' (%s)' % package if package else '', message), flush=True)

    section('Read the distribution')
    distribution, distribution_url, index_entry = load_distribution(rosdistro_url, rosdistro)
    print('Read %s: %d repositories.' % (distribution_url, len(distribution['repositories'])))
    targets = params.get('targets')
    if targets is None:
        targets = [{'os': os_name, 'version': version, 'required': True}
                   for os_name, versions in sorted((distribution.get('release_platforms') or {}).items())
                   for version in versions]

    section('Look at each release')
    checked = {}
    for name, entry in sorted(distribution['repositories'].items()):
        release, message = read_release(name, entry if isinstance(entry, dict) else {})
        if message:
            problem(str(name), message)
        if not release:
            continue
        commit, message = tag_commit(release['url'], release['tag'])
        known = archived.get((name, release['version']))
        record = dict(release, commit=commit, packages=[], skipped=[])
        releases.append(record)
        # The list of packages to skip may change for an archived release,
        # and so may the build settings: the tarball stays the same, and
        # only what is built from it, or how, changes. The release is then
        # read again, at the archived commit.
        # So is a release whose record is from before groups were
        # recorded.
        reread = bool(known) and (
            sorted(known.get('skipped', [])) != release['skip']
            or any('group_depends' not in p for p in known['packages'])
            or {p['name']: p['build'] for p in known['packages'] if p.get('build')} != release['build'])
        if reread and commit != known['commit']:
            problem(name, 'the release has to be read again, because the packages to skip or the build '
                          'settings changed or its record is an old one, but tag %s no longer names '
                          'the archived commit %s' % (release['tag'], known['commit']))
        if known and not reread:
            # Already archived: builds read the archive, whatever upstream
            # does. What is worth knowing is whether the tag still says
            # the same thing.
            record.update(state='archived', commit=known['commit'], packages=known['packages'],
                          skipped=known.get('skipped', []))
            # What was archived is the release. An entry that now says
            # something else about the same version cannot take effect.
            for what, was, now in (('url', known.get('url'), release['url']),
                                   ('tag', known.get('tag'), release['tag'])):
                if was is not None and was != now:
                    problem(name, 'version %s is already archived with another %s; a change to a release '
                                  'needs a new version' % (release['version'], what))
            if commit != known['commit']:
                record['state'] = 'moved'
                moved.append({'repository': name, 'version': release['version'], 'tag': release['tag'],
                              'archived_commit': known['commit'], 'commit_now': commit})
                print('MOVED %s: tag %s was archived as %s and now %s' % (
                    name, release['tag'], known['commit'],
                    'names ' + commit if commit else 'is gone'), flush=True)
            else:
                print('%s %s: archived, tag unchanged.' % (name, release['version']))
            continue
        record['state'] = 'failed'
        if message:
            problem(name, message)
            continue
        directory = os.path.join(WORK, 'check', name)
        message = fetch_tag(release['url'], release['tag'], commit, directory)
        if message:
            problem(name, message)
            continue
        found, invalid = find_packages(directory)
        for message in invalid:
            problem(name, message)
        names = [package['name'] for package in found]
        for package in found:
            if package['version'] != release['version']:
                problem(name, 'its version is %s, and the release is %s' % (package['version'], release['version']),
                        package['name'])
        for duplicate in sorted({n for n in names if names.count(n) > 1}):
            problem(name, 'the source holds it more than once', duplicate)
        for skipped in release['skip']:
            if skipped not in names:
                problem(name, 'it is to be skipped, but the source has no such package', skipped)
        kept = [package for package in found if package['name'] not in release['skip']]
        if not kept:
            problem(name, 'the release holds no packages')
        if release['listed'] is not None and sorted(release['listed']) != sorted(p['name'] for p in kept):
            problem(name, '"packages" lists %s, and the source holds %s' % (
                ', '.join(sorted(release['listed'])) or 'nothing', ', '.join(sorted(p['name'] for p in kept))))
        record['packages'], wrong = with_build(kept, release['build'])
        for message, package in wrong:
            problem(name, message, package)
        record['skipped'] = release['skip']
        checked[name] = kept
        if all(p['repository'] != name for p in problems):
            record['state'] = 'new'
        print('%s %s: tag %s is commit %s, %d packages%s.' % (
            name, release['version'], release['tag'], commit, len(kept),
            '' if record['state'] == 'new' else ', with problems'))

    # The member that is preferred of a group has to be one of its members.
    members = {}
    for record in releases:
        for package in record['packages']:
            for group in package.get('groups', []):
                members.setdefault(group, set()).add(package['name'])
    for record in releases:
        for package in record['packages']:
            for settings in package.get('build', {}).values():
                for group, member in sorted(settings.get(ONE_OF, {}).items()):
                    if member not in members.get(group, ()):
                        problem(record['repository'], '%s is to be preferred of the group %s, and is not a '
                                                      'member of it' % (member, group), package['name'])

    section('Resolve rosdep keys')
    # A key is another released package, or it has a rule on the target.
    released = {}
    for record in releases:
        for package in record['packages']:
            other = released.setdefault(package['name'], record['repository'])
            if other != record['repository']:
                problem(record['repository'], 'repository %s releases a package of this name too' % other,
                        package['name'])
    warnings, unsupported = [], []
    # Where a target need not build every package, the rules decide what
    # it builds, and the rules can change with no release changing. So
    # for such a target every release is looked at, each time.
    lenient = any(not t.get('required', True) for t in targets)
    if checked or lenient:
        # rosdep is given a distribution file written from what was found
        # above, with every release's packages in it. The rosdistro's own
        # file does not list packages, and an entry in it that is wrong
        # must be reported here, not trip rosdep up.
        write_local_rosdistro(os.path.join(WORK, 'rosdistro'), rosdistro, index_entry,
                              distribution.get('release_platforms') or {},
                              [dict(record, packages=[p['name'] for p in record['packages']],
                                    groups={p['name']: p.get('groups', []) for p in record['packages']})
                               for record in releases if record['packages']])
        env['ROSDISTRO_INDEX_URL'] = 'file://' + os.path.join(WORK, 'rosdistro', 'index-v4.yaml')
        os.environ['ROSDISTRO_INDEX_URL'] = env['ROSDISTRO_INDEX_URL']
        fetch_rules(rosdistro_url, rosdistro, rules, env)
        resolvers = [Target(rosdistro, t['os'], t['version'], t.get('required', True), t.get('skip_keys', ()))
                     for t in targets]
        for record in sorted(releases, key=lambda record: record['repository']):
            name, new = record['repository'], record['repository'] in checked
            for package in record['packages']:
                for kind in ('depends', 'test_depends'):
                    for key in package.get(kind, []):
                        if key in released:
                            continue
                        for target in resolvers:
                            # A target that must build everything is asked
                            # about a release when the release comes in.
                            if target.required and not new:
                                continue
                            why = target.problem_with(key)
                            if not why:
                                continue
                            message = 'the key %s does not resolve on %s: %s' % (key, target.label, why)
                            if target.required:
                                problem(name, message, package['name'])
                            else:
                                unsupported.append({
                                    'repository': name, 'package': package['name'], 'os': target.os_name,
                                    'version': target.os_version, 'key': key, 'why': why,
                                    'test_only': kind == 'test_depends'})
                                print('UNSUPPORTED %s (%s): %s' % (name, package['name'], message), flush=True)
        # A problem found here takes the release back out.
        for record in releases:
            if record['state'] == 'new' and any(p['repository'] == record['repository'] for p in problems):
                record['state'] = 'failed'
    else:
        print('No release is new; nothing to resolve.')

    for record in releases:
        record.pop('listed', None)

    return {
        'job': 'release_check',
        'rosdistro': rosdistro,
        'rosdistro_url': rosdistro_url,
        'targets': targets,
        'releases': releases,
        'problems': problems,
        'moved_tags': moved,
        'warnings': warnings,
        'unsupported': unsupported,
    }, ('release_check_failed', '%d problems' % len(problems)) if problems else None


def tools_check(params):
    """
    The tools check: what the release check is for releases, for the
    tools file of a rosdistro. It needs none of the tools, so it can run
    before any of them is built: on an image without them.
    """
    rosdistro_url = params.get('rosdistro_url', DEFAULT_ROSDISTRO_URL).rstrip('/')
    problems = []
    section('Look at each tool')
    tools, moved, binaries = check_tools(
        params, rosdistro_url,
        lambda name, message: (problems.append({'repository': None, 'tool': name, 'package': None,
                                                'message': message}),
                               print('PROBLEM tool %s: %s' % (name, message), flush=True)))
    return {
        'job': 'tools_check',
        'rosdistro_url': rosdistro_url,
        'tools': tools,
        'binaries': binaries,
        'problems': problems,
        'moved_tool_tags': moved,
    }, ('tools_check_failed', '%d problems' % len(problems)) if problems else None


def install_tools(params):
    """
    The release check and the source archive job read package manifests
    and resolve rosdep keys, with tools that are tool packages
    themselves. They are installed from the job's repositories first.
    """
    repositories, packages = params.get('repositories', []), params.get('tool_packages', [])
    check_job_tools(repositories, packages)
    if repositories or packages:
        section('Add repositories and install the tools')
        prepare_system(repositories, packages, dict(os.environ, DEBIAN_FRONTEND='noninteractive'))


def source_archive(params):
    rosdistro = params.get('rosdistro', 'rolling')
    os.environ['ROS_DISTRO'] = rosdistro
    release, message = read_release(params.get('repository'), {'release': {
        'url': params.get('url'), 'version': params.get('version'),
        'tags': {'release': '{version}'}, 'skip': params.get('skip', []),
        'build': params.get('build', {})}})
    tag, commit = params.get('tag', ''), params.get('commit', '')
    if message or not release or not TAG.match(tag) or '..' in tag or not COMMIT.match(commit):
        raise Failure('bad_parameters', message or 'the release is not described properly', EXIT_FAILED)
    name, version = release['repository'], release['version']

    section('Fetch %s at tag %s' % (name, tag))
    directory = os.path.join(WORK, 'archive', name)
    message = fetch_tag(release['url'], tag, commit, directory)
    if message:
        raise Failure('fetch_failed', message, EXIT_FAILED)

    section('Read the packages')
    found, invalid = find_packages(directory)
    kept = [package for package in found if package['name'] not in release['skip']]
    wrong = [p['name'] for p in kept if p['version'] != version]
    if invalid or wrong or not kept:
        raise Failure('bad_source', '; '.join(invalid) or 'the packages do not all have version %s' % version,
                      EXIT_FAILED)
    packages, wrong = with_build(kept, release['build'])
    if wrong:
        raise Failure('bad_parameters', '; '.join('%s: %s' % (package, message) for message, package in wrong),
                      EXIT_FAILED)
    for package in kept:
        print('%s %s (%s) in %s' % (package['name'], package['version'], package['build_type'], package['path']))

    section('Make the tarball')
    tarball = os.path.join(OUT_DIR, 'source.tar.gz')
    size, sha256 = make_tarball(directory, commit, '%s-%s/' % (name, version), tarball)
    record = {
        'rosdistro': rosdistro,
        'rosdistro_url': params.get('rosdistro_url', ''),
        'repository': name,
        'url': release['url'],
        'version': version,
        'tag': tag,
        'commit': commit,
        'sha256': sha256,
        'size': size,
        'packages': packages,
        'skipped': release['skip'],
    }
    with open(os.path.join(OUT_DIR, 'record.json'), 'w') as f:
        json.dump(record, f, indent=1)
        f.write('\n')
    print('%s: %d bytes, sha256 %s' % (os.path.basename(tarball), record['size'], record['sha256']))
    return dict(record, job='source_archive'), None


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    results, status, message, code = {}, 'success', '', EXIT_OK
    try:
        with open(os.path.join(JOB_DIR, 'params.json')) as f:
            params = json.load(f)
        jobs = {'release_check': release_check, 'source_archive': source_archive,
                'tools_check': tools_check, 'tool_archive': tool_archive}
        if params.get('job') not in jobs:
            raise Failure('bad_parameters', '"job" must be one of %s' % ', '.join(sorted(jobs)), EXIT_FAILED)
        if params['job'] in ('release_check', 'source_archive'):
            install_tools(params)
        results, failed = jobs[params['job']](params)
        if failed:
            status, message, code = failed[0], failed[1], EXIT_FAILED
    except Failure as failure:
        status, message, code = failure.status, str(failure), failure.code
        print('error: %s' % failure, flush=True)
    results.update(schema_version=1, status=status, message=message)
    with open(os.path.join(OUT_DIR, 'results.json'), 'w') as f:
        json.dump(results, f, indent=1)
        f.write('\n')
    section('Result: %s%s' % (status, ' (%s)' % message if message else ''))
    return code


if __name__ == '__main__':
    sys.exit(main())
