# Copyright 2026 The ros2ci authors
# SPDX-License-Identifier: Apache-2.0
#
# The image that builds the tool packages that are RPMs: what the builds
# for RHEL need that is not a ROS package and that the distribution does
# not have, such as bloom-rpm-macros.
#
# Such a package is built once, from a spec kept in the rosdistro, and is
# for every architecture. The job image for RHEL installs it, so it cannot
# be built there: this image has only what rpmbuild needs.
#
# Nothing here comes from a ROS package repository.

FROM docker.io/library/almalinux:10

# The RPM macros for Python are there because specs use them in the
# names of the packages they need. createrepo_c describes what was built
# for a repository. The dnf plugins are there for "dnf builddep", which
# installs what a spec says its build needs.
RUN dnf install -y \
        createrepo_c \
        dnf-plugins-core \
        glibc-langpack-en \
        python3 \
        python3-rpm-macros \
        redhat-rpm-config \
        rpm-build \
    && dnf clean all

ENV LANG=en_US.UTF-8

# The job scripts: what runs in the container for each kind of job. Last,
# because they change most often and everything above stays cached.
COPY job-scripts /opt/job-scripts
