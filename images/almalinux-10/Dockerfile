# Copyright 2026 The ros2ci authors
# SPDX-License-Identifier: Apache-2.0

# Job image for RHEL 10 and its rebuilds, built on AlmaLinux 10: the base
# system and the build tools.
#
# What is being built brings its own dependencies; a job installs them
# when it starts. This image only saves each job from installing the
# tools every job needs.
#
# The build context is the images directory, so that every image can
# copy in the same job scripts.

FROM docker.io/library/almalinux:10

# EPEL and CRB hold packages that builds commonly need and the base
# repositories leave out. The RPM macros for Python are there because
# rosdep rules for RHEL use them in package names.
RUN dnf install -y dnf-plugins-core epel-release \
    && dnf config-manager --set-enabled crb \
    && dnf install -y \
        cmake \
        gcc \
        gcc-c++ \
        git \
        glibc-langpack-en \
        make \
        patch \
        python3 \
        python3-devel \
        python3-pip \
        python3-rpm-macros \
        which \
    && dnf clean all

# Tools and tests assume a UTF-8 locale.
ENV LANG=en_US.UTF-8

# The build tools are the distribution's packages, so that a build and its
# tests see the same Python packages a user of the distribution has. In
# particular nothing here may bring a pytest of its own.
#
# pytest-repeat and pytest-rerunfailures are what colcon uses to run a
# failed pytest again under --retest-until-pass. Without them a Python
# test that fails once is not retried. ci.ros2.org installs both.
RUN dnf install -y \
        python3-catkin_pkg \
        python3-colcon-common-extensions \
        python3-colcon-ros-domain-id-coordinator \
        python3-pytest-repeat \
        python3-pytest-rerunfailures \
        python3-pyyaml \
        python3-rosdistro \
        python3-rospkg \
        python3-vcstool \
    && dnf clean all

# An environment for what is installed with pip. It sees the system's
# packages, because what is built needs them.
RUN python3 -m venv --system-site-packages /opt/ci
ENV PATH=/opt/ci/bin:$PATH

# What a package build needs: rpmbuild, createrepo_c to describe the
# packages it built for a repository, and bloom's dynamic RPM support,
# which is what build.ros2.org builds RHEL 10 packages with. It has two
# halves, kept at the same version:
#
# - bloom itself, which writes a package's spec file from its package.xml.
#   Installed without dependencies; they are the packages beside it.
# - the bloom-rpm-macros package, whose macros resolve a package's
#   dependencies through rosdep while rpmbuild runs. It is a tool
#   package, which the build system builds and publishes itself: a job
#   installs it from the repository it names when it starts, so it is
#   not in this image. What it needs of the distribution is: rosdep,
#   which is the distribution's own here.
RUN dnf install -y \
        createrepo_c \
        python3-dateutil \
        python3-empy \
        python3-packaging \
        python3-rosdep \
        rpm-build \
    && dnf clean all
RUN /opt/ci/bin/pip install --no-cache-dir --no-deps bloom==0.14.4

# The job scripts: what runs in the container for each kind of job. Last,
# because they change most often and everything above stays cached.
COPY job-scripts /opt/job-scripts
