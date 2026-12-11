#!/usr/bin/env python3
# Copyright 2026 The ros2ci authors
# SPDX-License-Identifier: Apache-2.0

"""
The tool build job: Debian packages of a Python project that is not a
ROS package, such as catkin_pkg or a part of colcon.

The project says how it is packaged in its ``stdeb.cfg``, which the
release tool of the real packages reads
(ros-infrastructure/ros_release_python). This job does what that tool
does, with the same arguments: for each section of the file it runs
stdeb once, which leaves one binary package and its source package. A
project with two sections, such as catkin_pkg, makes two of each.

The packages are for every architecture and for every Ubuntu and Debian
release from the one of this image on. Their versions are the project's
own and carry nothing of a target: ``<version>-<Debian-Version>``.

Two things differ from the release tool, because the packaging tools of
today refuse what those of its time let pass:

- A maintainer without an address is replaced by the author, and of
  several authors the first is named. dpkg does not accept a changelog
  without an address, or with more than one.
- The packaging does not run tests. What it would run is a search for
  unit tests over the installed modules, which takes a module such as
  ``catkin_pkg.cli.test_changelog`` for one.

**A binary** is a set of package files that cannot be built here,
because their source is not public. With ``fetch`` the job builds
nothing: it fetches each file, checks it against the hash it must have
and against the name, version and architecture it is said to hold, and
hands the files over unchanged, described for a repository as built
packages are.

**A tool with a spec** is built as an RPM. The project has no packaging
for one of its own, so the spec is kept in the rosdistro and comes as a
parameter. The job runs ``rpmbuild`` on it with the source tarball as
its one source, which leaves one package for every architecture and its
source package. What the spec's ``BuildRequires`` name is installed
first, from the distribution. This needs an image with ``rpmbuild``; the other kinds
need one with stdeb.

Inputs: the source tarball, as the source archive job made it; none for
a binary.

Parameters (``params.json``):

``project``
    The name of the project, which names the build.
``source``
    The name of the input that holds the source. Default
    ``source.tar.gz``.
``version``
    The version the project must have. Optional.
``debian_version``
    The Debian version to give every package, in place of the one in
    ``stdeb.cfg``. Optional; for a package that has to be made again
    from the same source.
``upstream_version_suffix``
    What follows the project's version in every package's version, in
    place of the ``Upstream-Version-Suffix`` of ``stdeb.cfg``. Optional;
    for a package that has to rank above one of the same name and
    version that a distribution has of its own.
``spec``
    For a tool that is built as an RPM: the text of its spec file.
``dist``
    With ``spec``: what ``%{?dist}`` in the spec stands for, such as
    ``.el10``: the suffix of the repository the package is published in.
    Default: what this image says.
``fetch``
    For a binary, in place of a build: the package files to fetch, a
    list of objects with ``url``, ``sha256``, ``name``, ``version`` and
    ``architecture``.
``packages``
    The packages the build must leave, as the release check told them
    from the source: a list of objects with ``name`` and ``version``.
    Optional. A build that leaves other packages, or other versions,
    fails.

Results: ``packages/`` with the binary and source packages,
``repo-metadata.json`` describing them for a repository, and
``results.json``, which lists each package with its version under
``built``.

The packages are not installed here to see that they install. This image
is the oldest release they are for, and what they need of a newer
release's own packages need not exist on it: Ubuntu 22.04 has no colcon
of its own, and Ubuntu 26.04 supplies four parts of it.
"""

import configparser
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time

from core_workspace import EXIT_FAILED, EXIT_INFRASTRUCTURE, EXIT_OK
from core_workspace import Failure, IN_DIR, JOB_DIR, OUT_DIR
from core_workspace import retry, run, section
from package_build import control_fields, output_of, rpm_repository_metadata, sha256_of

WORK = '/ws'
SOURCE_DIR = os.path.join(WORK, 'source')

NAME = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]*$')
VERSION = re.compile(r'^[0-9][0-9A-Za-z.+~]*$')
DEBIAN_VERSION = re.compile(r'^[0-9A-Za-z.+~]+$')
# One setting for the project's setup.py, as stdeb.cfg gives them.
SETTING = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*=[A-Za-z0-9_.,:/+-]*$')
UNSET = ('', 'UNKNOWN', 'None')


def debian_name(name):
    """A Python project's name as part of a Debian package name."""
    return name.lower().replace('_', '-')


class ToolJob:

    def __init__(self, params):
        self.project = params.get('project', '')
        self.source = params.get('source', 'source.tar.gz')
        self.debian_version = params.get('debian_version')
        if not isinstance(self.project, str) or not NAME.match(self.project):
            raise Failure('bad_parameters', '"project" must be the name of the project', EXIT_FAILED)
        if self.debian_version is not None and not (
                isinstance(self.debian_version, str) and DEBIAN_VERSION.match(self.debian_version)):
            raise Failure('bad_parameters', '"debian_version" must be a Debian version', EXIT_FAILED)
        self.suffix = params.get('upstream_version_suffix')
        if self.suffix is not None and not (
                isinstance(self.suffix, str) and DEBIAN_VERSION.match(self.suffix)):
            raise Failure('bad_parameters', '"upstream_version_suffix" must be a part of a Debian version',
                          EXIT_FAILED)
        self.fetch = params.get('fetch')
        if self.fetch is not None and not (isinstance(self.fetch, list) and self.fetch and all(
                isinstance(one, dict) and all(isinstance(one.get(key), str) for key in (
                    'url', 'sha256', 'name', 'version', 'architecture'))
                and re.match(r'^https?://[A-Za-z0-9][A-Za-z0-9.-]*(:[0-9]+)?(/[A-Za-z0-9._~+-]+)+\.deb$', one['url'])
                and re.match(r'^[0-9a-f]{64}$', one['sha256']) for one in self.fetch)):
            raise Failure('bad_parameters', '"fetch" must list package files, each with its url, sha256, name, '
                                            'version and architecture', EXIT_FAILED)
        self.spec, self.dist = params.get('spec'), params.get('dist')
        if self.spec is not None and not (isinstance(self.spec, str) and self.spec.strip()
                                          and len(self.spec) <= 32 * 1024):
            raise Failure('bad_parameters', '"spec" must be the text of a spec file', EXIT_FAILED)
        if self.dist is not None and not (
                isinstance(self.dist, str) and re.match(r'^\.?[0-9A-Za-z.+~]{1,32}$', self.dist)):
            raise Failure('bad_parameters', '"dist" must be the end of a package version, such as .el10',
                          EXIT_FAILED)
        self.format = 'rpm' if self.spec is not None else 'deb'
        self.wanted_version = params.get('version')
        if self.wanted_version is not None and not (
                isinstance(self.wanted_version, str) and VERSION.match(self.wanted_version)):
            raise Failure('bad_parameters', '"version" must be a version', EXIT_FAILED)
        self.expected = params.get('packages')
        if self.expected is not None and not (isinstance(self.expected, list) and all(
                isinstance(package, dict) and isinstance(package.get('name'), str)
                and isinstance(package.get('version'), str) for package in self.expected)):
            raise Failure('bad_parameters', '"packages" must list packages, each with its name and version',
                          EXIT_FAILED)
        self.env = dict(os.environ, DEBIAN_FRONTEND='noninteractive', PYTHONUNBUFFERED='1',
                        DEB_BUILD_OPTIONS='nocheck')
        self.stages, self.artifacts, self.built, self.warnings = [], [], [], []
        self.version = ''

    def stage(self, name, function):
        section(name)
        started = time.time()
        try:
            function()
        except Failure:
            self.stages.append({'name': name, 'seconds': round(time.time() - started, 1), 'ok': False})
            raise
        self.stages.append({'name': name, 'seconds': round(time.time() - started, 1), 'ok': True})

    def unpack(self):
        archive = os.path.join(IN_DIR, self.source)
        if not os.path.isfile(archive):
            raise Failure('bad_parameters', 'there is no input named %s' % self.source, EXIT_FAILED)
        os.makedirs(SOURCE_DIR)
        try:
            with tarfile.open(archive) as tar:
                # Refuses members that would land outside the directory.
                tar.extractall(SOURCE_DIR, filter='data')
        except (tarfile.TarError, OSError) as e:
            raise Failure('bad_source', 'the source tarball cannot be unpacked: %s' % e, EXIT_FAILED)
        found = sorted(directory for directory, _, files in os.walk(SOURCE_DIR)
                       if 'stdeb.cfg' in files and 'setup.py' in files)
        # The project is the top of the source, or the one directory in it.
        tops = [d for d in found if os.path.relpath(d, SOURCE_DIR).count(os.sep) == 0]
        if len(tops) != 1:
            raise Failure('bad_source', 'the source has no setup.py with a stdeb.cfg beside it at its top',
                          EXIT_FAILED)
        self.tree = tops[0]
        self.check_debian_directory()
        config = configparser.RawConfigParser()
        try:
            config.read(os.path.join(self.tree, 'stdeb.cfg'))
        except configparser.Error as e:
            raise Failure('bad_source', 'stdeb.cfg cannot be read: %s' % e, EXIT_FAILED)
        self.config = config
        print('Found %s in %s, with %s.' % (
            self.project, os.path.relpath(self.tree, SOURCE_DIR) or '.',
            'the sections ' + ', '.join(config.sections()) if config.sections() else 'no sections'))

    def check_debian_directory(self):
        """
        A project may bring patches for its packaging, in debian/patches,
        as several parts of colcon do: stdeb applies them. Anything else
        in a debian directory would be packaging of the project's own,
        which is not what is built here.
        """
        debian = os.path.join(self.tree, 'debian')
        if not os.path.lexists(debian):
            return
        inside = sorted(os.listdir(debian)) if os.path.isdir(debian) and not os.path.islink(debian) else None
        if inside != ['patches']:
            raise Failure('bad_source', 'the project has a debian directory of its own, with more than patches',
                          EXIT_FAILED)

    def setup(self, settings, *questions):
        """What the project's setup.py answers, a line for each question."""
        result = subprocess.run([sys.executable, 'setup.py'] + list(questions), cwd=self.tree,
                                env=dict(self.env, **settings), stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, errors='replace')
        lines = [line.strip() for line in result.stdout.splitlines()]
        if result.returncode != 0 or len(lines) < len(questions):
            sys.stdout.write(result.stderr)
            raise Failure('bad_source', 'setup.py does not say its %s' % ', '.join(
                question.lstrip('-') for question in questions), EXIT_FAILED)
        return lines[-len(questions):]

    def builds(self):
        """
        The packages to build: one for each section of stdeb.cfg, or one
        from its defaults when it has no sections.
        """
        sections = self.config.sections() or [configparser.DEFAULTSECT]
        builds = []
        for name in sections:
            get = lambda option, default='': self.config.get(name, option, fallback=default).strip()  # noqa: E731
            if self.config.has_option(name, 'No-Python3'):
                print('%s is not for Python 3; left out.' % name)
                continue
            settings = {}
            for setting in get('Setup-Env-Vars').split():
                if not SETTING.match(setting):
                    raise Failure('bad_source', 'stdeb.cfg has a setting that cannot be used: %r' % setting,
                                  EXIT_FAILED)
                key, value = setting.split('=', 1)
                settings[key] = value
            project, version, maintainer, address, author, author_address = self.setup(
                settings, '--name', '--version', '--maintainer', '--maintainer-email', '--author',
                '--author-email')
            # With sections, a section is for the project of its name.
            if name != configparser.DEFAULTSECT and debian_name(project) != debian_name(name):
                raise Failure('bad_source', 'the section %s of stdeb.cfg builds a project named %s' % (
                    name, project), EXIT_FAILED)
            if not VERSION.match(version):
                raise Failure('bad_source', 'version %r cannot be a package version' % version, EXIT_FAILED)
            if self.version and version != self.version:
                raise Failure('bad_source', 'the sections of stdeb.cfg build different versions', EXIT_FAILED)
            self.version = version
            if self.wanted_version is not None and version != self.wanted_version:
                raise Failure('bad_source', 'the project has version %s, and %s was asked for' % (
                    version, self.wanted_version), EXIT_FAILED)
            debian_version = self.debian_version or get('Debian-Version', '1')
            if not DEBIAN_VERSION.match(debian_version):
                raise Failure('bad_source', 'Debian-Version %r cannot be used' % debian_version, EXIT_FAILED)
            if maintainer in UNSET or address in UNSET:
                maintainer, address = author, author_address
            # Several people, as rosdistro names its authors, with their
            # addresses in the same order: the first of them. dpkg takes
            # one name and one address.
            if ',' in address:
                maintainer, address = maintainer.split(',')[0].strip(), address.split(',')[0].strip()
            if maintainer in UNSET or address in UNSET or not re.match(r'^[^<>\n]+$', maintainer) \
                    or not re.match(r'^[^<>\s]+@[^<>\s]+$', address):
                raise Failure('bad_source', 'setup.py names neither a maintainer nor an author with an address',
                              EXIT_FAILED)
            suffix = self.suffix if self.suffix is not None else get('Upstream-Version-Suffix')
            builds.append({'section': name, 'settings': settings, 'project': project, 'suffix': suffix,
                           'source': 'python3-' + debian_name(project), 'debian_version': debian_version,
                           'maintainer': '%s <%s>' % (maintainer, address)})
        if not builds:
            raise Failure('bad_source', 'stdeb.cfg leaves nothing to build for Python 3', EXIT_FAILED)
        return builds

    def build(self):
        packages = os.path.join(OUT_DIR, 'packages')
        os.makedirs(packages, exist_ok=True)
        for build in self.builds():
            print('\n-- %s, as %s' % (build['project'], build['source']), flush=True)
            dist = os.path.join(self.tree, 'deb_dist')
            for leftover in (dist, os.path.join(self.tree, 'dist')):
                shutil.rmtree(leftover, ignore_errors=True)
            # The arguments of ros_release_python, and the maintainer.
            code = run([sys.executable, 'setup.py', '--command-packages=stdeb.command',
                        'sdist_dsc', '--source', build['source'],
                        '--with-python3', 'true', '--with-python2', 'false',
                        '--force-x-python3-version', '--debian-version', build['debian_version'],
                        '--maintainer', build['maintainer']]
                       + (['--upstream-version-suffix', build['suffix']] if build['suffix'] else [])
                       + ['bdist_deb'],
                       cwd=self.tree, env=dict(self.env, **build['settings']))
            if code != 0:
                raise Failure('build_failed', 'the build of %s failed' % build['source'], EXIT_FAILED)
            made = sorted(path for pattern in ('*.deb', '*.dsc', '*.orig.tar.*', '*.debian.tar.*', '*.diff.gz')
                          for path in glob.glob(os.path.join(dist, pattern)))
            debs = [path for path in made if path.endswith('.deb')]
            if len(debs) != 1 or not any(path.endswith('.dsc') for path in made):
                raise Failure('build_failed', 'the build of %s did not leave one binary package and its '
                                              'source package' % build['source'], EXIT_FAILED)
            fields = dict(control_fields(output_of(['dpkg-deb', '-f', debs[0]])))
            expected = '%s-%s' % (self.expected_upstream(build), build['debian_version'])
            if fields.get('Architecture') != 'all':
                raise Failure('build_failed', '%s is for %s, and a tool package must be for all architectures'
                              % (fields.get('Package'), fields.get('Architecture')), EXIT_FAILED)
            if fields.get('Version') != expected:
                raise Failure('build_failed', '%s has version %s, not the expected %s' % (
                    fields.get('Package'), fields.get('Version'), expected), EXIT_FAILED)
            run(['dpkg-deb', '--info', debs[0]])
            for path in made:
                name = os.path.basename(path)
                if os.path.exists(os.path.join(packages, name)):
                    raise Failure('build_failed', 'two sections of stdeb.cfg left a file named %s' % name,
                                  EXIT_FAILED)
                shutil.copy(path, packages)
                self.artifacts.append({'name': 'packages/' + name, 'bytes': os.path.getsize(path),
                                       'sha256': sha256_of(path)})
            self.built.append({'package': fields['Package'], 'version': fields['Version'],
                               'section': build['section']})
        self.check_expected()

    def check_expected(self):
        """The build must leave the packages that were asked for, and no others."""
        if self.expected is not None:
            built = sorted((package['package'], package['version']) for package in self.built)
            expected = sorted((package['name'], package['version']) for package in self.expected)
            if built != expected:
                raise Failure('build_failed', 'the build left %s, and %s was expected' % (
                    ', '.join('%s %s' % pair for pair in built),
                    ', '.join('%s %s' % pair for pair in expected)), EXIT_FAILED)

    def build_rpm(self):
        """Build the one package of the spec, and its source package."""
        archive = os.path.join(IN_DIR, self.source)
        if not os.path.isfile(archive):
            raise Failure('bad_parameters', 'there is no input named %s' % self.source, EXIT_FAILED)
        top = os.path.join(WORK, 'rpmbuild')
        for directory in ('SPECS', 'SOURCES'):
            os.makedirs(os.path.join(top, directory))
        spec = os.path.join(top, 'SPECS', self.project + '.spec')
        with open(spec, 'w') as f:
            f.write(self.spec)
        defines = ['--define', '_topdir ' + top]
        if self.dist is not None:
            defines += ['--define', 'dist ' + self.dist]
        # The spec has one source, by any name: the project at its tag.
        parsed = subprocess.run(['rpmspec', '-P'] + defines + [spec], stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, errors='replace')
        if parsed.returncode != 0:
            sys.stdout.write(parsed.stderr)
            raise Failure('bad_source', 'the spec cannot be read', EXIT_FAILED)
        sources = re.findall(r'^Source[0-9]*\s*:\s*(\S+)\s*$', parsed.stdout, re.M | re.I)
        if len(sources) != 1 or not NAME.match(sources[0].rsplit('/', 1)[-1]):
            raise Failure('bad_source', 'the spec must have one source, which is the project at its tag',
                          EXIT_FAILED)
        shutil.copy(archive, os.path.join(top, 'SOURCES', sources[0].rsplit('/', 1)[-1]))
        # What the spec says its build needs, of the distribution.
        if re.search(r'^BuildRequires\s*:', parsed.stdout, re.M | re.I):
            if retry(3, ['dnf', 'builddep', '-y'] + [
                    option for define in defines[1::2] for option in ('-D', define)] + [spec],
                    env=self.env) != 0:
                raise Failure('dependencies_failed', 'what the spec needs to be built could not be installed',
                              EXIT_INFRASTRUCTURE)
        code = run(['rpmbuild'] + defines + ['-ba', spec], env=self.env)
        if code != 0:
            raise Failure('build_failed', 'the build of the package failed', EXIT_FAILED)
        made = sorted(glob.glob(os.path.join(top, 'RPMS', '*', '*.rpm'))
                      + glob.glob(os.path.join(top, 'SRPMS', '*.src.rpm')))
        binaries = [path for path in made if not path.endswith('.src.rpm')]
        if len(binaries) != 1 or len(made) != 2:
            raise Failure('build_failed', 'the build did not leave one binary package and its source package',
                          EXIT_FAILED)
        packages = os.path.join(OUT_DIR, 'packages')
        os.makedirs(packages, exist_ok=True)
        for path in made:
            name, version, arch = output_of(
                ['rpm', '-qp', '--qf', '%{NAME} %{VERSION}-%{RELEASE} %{ARCH}', path]).split()
            if path in binaries:
                if arch != 'noarch':
                    raise Failure('build_failed', '%s is for %s, and a tool package must be for all '
                                                  'architectures' % (name, arch), EXIT_FAILED)
                run(['rpm', '-qp', '--qf', '%{NAME} %{VERSION}-%{RELEASE} %{ARCH}\\n'
                     '[  requires %{REQUIRENEVRS}\\n][  provides %{PROVIDENEVRS}\\n]', path])
                run(['rpm', '-qpl', path])
                self.built.append({'package': name, 'version': version, 'section': 'spec'})
                self.version = version.rsplit('-', 1)[0]
            shutil.copy(path, packages)
            self.artifacts.append({'name': 'packages/' + os.path.basename(path),
                                   'bytes': os.path.getsize(path), 'sha256': sha256_of(path)})
        if self.wanted_version is not None and self.version != self.wanted_version:
            raise Failure('build_failed', 'the package has version %s, and %s was asked for' % (
                self.version, self.wanted_version), EXIT_FAILED)
        self.check_expected()

    def fetch_packages(self):
        """Fetch the package files of a binary, and see that they are what was asked for."""
        import hashlib
        import urllib.error
        import urllib.request

        packages = os.path.join(OUT_DIR, 'packages')
        os.makedirs(packages, exist_ok=True)
        self.version = self.wanted_version or ''
        for one in self.fetch:
            name = one['url'].rsplit('/', 1)[1]
            path = os.path.join(packages, name)
            if os.path.exists(path):
                raise Failure('bad_parameters', 'two of the files are named %s' % name, EXIT_FAILED)
            print('%s' % one['url'], flush=True)
            for attempt in (1, 2, 3):
                digest = hashlib.sha256()
                try:
                    with urllib.request.urlopen(one['url'], timeout=120) as response, open(path, 'wb') as f:
                        for block in iter(lambda: response.read(1 << 20), b''):
                            digest.update(block)
                            f.write(block)
                    break
                except urllib.error.HTTPError as e:
                    raise Failure('fetch_failed', '%s: %s' % (one['url'], e), EXIT_FAILED)
                except OSError as e:
                    if attempt == 3:
                        raise Failure('fetch_failed', '%s: %s' % (one['url'], e), EXIT_INFRASTRUCTURE)
                    time.sleep(10 * attempt)
            if digest.hexdigest() != one['sha256']:
                raise Failure('fetch_failed', '%s has the SHA-256 %s, not %s: it is not the file that was '
                                              'listed' % (name, digest.hexdigest(), one['sha256']), EXIT_FAILED)
            fields = dict(control_fields(output_of(['dpkg-deb', '-f', path])))
            said = (fields.get('Package'), fields.get('Version'), fields.get('Architecture'))
            if said != (one['name'], one['version'], one['architecture']):
                raise Failure('fetch_failed', '%s holds %s %s for %s, not what its name says' % (
                    (name,) + tuple(str(part) for part in said)), EXIT_FAILED)
            print('%10d  %s %s' % (os.path.getsize(path), said[0], said[1]), flush=True)
            self.artifacts.append({'name': 'packages/' + name, 'bytes': os.path.getsize(path),
                                   'sha256': one['sha256']})
            self.built.append({'package': said[0], 'version': said[1], 'section': ''})

    def expected_upstream(self, build):
        """The project's version as the package carries it."""
        get = lambda option: self.config.get(build['section'], option, fallback='').strip()  # noqa: E731
        forced = get('Forced-Upstream-Version')
        return forced or get('Upstream-Version-Prefix') + self.version + build['suffix']

    def collect(self):
        packages = os.path.join(OUT_DIR, 'packages')
        if self.format == 'rpm':
            described = rpm_repository_metadata(packages, self.env)
            for one in described:
                print('%10d  %s' % (os.path.getsize(os.path.join(OUT_DIR, one['file'])),
                                    os.path.basename(one['file'])))
            with open(os.path.join(OUT_DIR, 'repo-metadata.json'), 'w') as f:
                json.dump({'version': 1, 'format': 'rpm', 'packages': described}, f)
                f.write('\n')
            print('Described %d packages for a repository.' % len(described))
            return
        described = []
        for name in sorted(os.listdir(packages)):
            path = os.path.join(packages, name)
            if name.endswith('.deb'):
                kind, control = 'binary', output_of(['dpkg-deb', '-f', path])
            elif name.endswith('.dsc'):
                kind = 'source'
                with open(path, errors='replace') as f:
                    control = f.read()
            else:
                continue
            fields = control_fields(control)
            if not fields:
                raise Failure('build_failed', 'the control fields of %s could not be read' % name, EXIT_FAILED)
            described.append({'file': 'packages/' + name, 'kind': kind, 'fields': fields})
            print('%10d  %s' % (os.path.getsize(path), name))
        with open(os.path.join(OUT_DIR, 'repo-metadata.json'), 'w') as f:
            json.dump({'version': 1, 'format': 'deb', 'packages': described}, f)
            f.write('\n')
        print('Described %d packages for a repository.' % len(described))

    def main(self):
        status, message, code = 'success', '', EXIT_OK
        try:
            if self.fetch is not None:
                self.stage('Fetch the package files', self.fetch_packages)
            elif self.format == 'rpm':
                self.stage('Build', self.build_rpm)
            else:
                self.stage('Unpack the source', self.unpack)
                self.stage('Build', self.build)
            self.stage('Collect', self.collect)
        except Failure as failure:
            status, message, code = failure.status, str(failure), failure.code
        tools = {
            'python': sys.version.split()[0],
            'rpm-build': output_of(['rpm', '-q', '--qf', '%{VERSION}-%{RELEASE}', 'rpm-build']),
            'createrepo_c': output_of(['rpm', '-q', '--qf', '%{VERSION}-%{RELEASE}', 'createrepo_c']),
        } if self.format == 'rpm' else {
            'python': sys.version.split()[0],
            'stdeb': output_of([sys.executable, '-c', 'import stdeb; print(stdeb.__version__)']),
            'setuptools': output_of([sys.executable, '-c', 'import setuptools; print(setuptools.__version__)']),
            'dpkg': output_of(['dpkg-query', '-W', '-f', '${Version}', 'dpkg']),
            'debhelper': output_of(['dpkg-query', '-W', '-f', '${Version}', 'debhelper']),
            'dh-python': output_of(['dpkg-query', '-W', '-f', '${Version}', 'dh-python']),
        }
        with open(os.path.join(OUT_DIR, 'results.json'), 'w') as f:
            json.dump({'schema_version': 1, 'job': 'tool_build', 'status': status, 'message': message,
                       'project': self.project, 'version': self.version, 'format': self.format,
                       'built': self.built, 'tools': tools, 'stages': self.stages,
                       'artifacts': self.artifacts, 'warnings': self.warnings}, f, indent=1)
            f.write('\n')
        section('Result: %s%s' % (status, ' (%s)' % message if message else ''))
        return code


if __name__ == '__main__':
    os.makedirs(OUT_DIR, exist_ok=True)
    try:
        with open(os.path.join(JOB_DIR, 'params.json')) as f:
            parameters = json.load(f)
        sys.exit(ToolJob(parameters).main())
    except Failure as failure:
        print('error: %s' % failure, flush=True)
        with open(os.path.join(OUT_DIR, 'results.json'), 'w') as f:
            json.dump({'schema_version': 1, 'job': 'tool_build', 'status': failure.status,
                       'message': str(failure)}, f, indent=1)
        sys.exit(failure.code)
