# Copyright 2026 The ros2ci authors
# SPDX-License-Identifier: Apache-2.0

# Job image for Ubuntu 26.04: the base system and the build tools.
#
# What is being built brings its own dependencies; a job installs them
# when it starts. This image only saves each job from installing the
# tools every job needs.
#
# The build context is the images directory, so that every image can
# copy in the same job scripts.

FROM docker.io/library/ubuntu:26.04

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        build-essential \
        ca-certificates \
        cmake \
        curl \
        git \
        locales \
        patch \
        python3 \
        python3-dev \
        python3-pip \
        python3-venv \
        tzdata \
    && rm -rf /var/lib/apt/lists/*

# Tools and tests assume a UTF-8 locale.
RUN locale-gen en_US.UTF-8
ENV LANG=en_US.UTF-8

# The tools a job runs, such as colcon, vcstool, catkin_pkg, rosdep, dyndeb
# and rosdoc2, are not in this image. They are tool packages, which the build
# system builds and publishes itself: a job installs them from the
# repository it names when it starts. So this image is the same wherever
# it is built, needs no package repository but the distribution's, and
# does not keep a tool that has since been published again.
#
# What is here is what those tools need of the distribution, so that a
# job has little left to install, and the distribution's own packages a
# build uses. Nothing here may bring a pytest of its own.
#
# pytest-repeat and pytest-rerunfailures are what colcon uses to run a
# failed pytest again under --retest-until-pass. Without them a Python
# test that fails once is not retried. ci.ros2.org installs both.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        doxygen \
        graphviz \
        lsb-release \
        python3-argcomplete \
        python3-breathe \
        python3-dateutil \
        python3-distlib \
        python3-distro \
        python3-docutils \
        python3-empy \
        python3-exhale \
        python3-jinja2 \
        python3-myst-parser \
        python3-notify2 \
        python3-packaging \
        python3-pkg-resources \
        python3-pyparsing \
        python3-pytest \
        python3-pytest-repeat \
        python3-pytest-rerunfailures \
        python3-setuptools \
        python3-sphinx \
        python3-sphinx-rtd-theme \
        python3-yaml \
        sudo \
    && rm -rf /var/lib/apt/lists/*

# An environment of the job's own, which sees the system's packages: the
# tools a job installs are among them, and what is built needs them.
RUN python3 -m venv --system-site-packages /opt/ci
ENV PATH=/opt/ci/bin:$PATH

# What a package build needs: the Debian packaging tools. dyndeb, which
# writes a ROS package's debian directory from its package.xml, is a tool
# package like the others and is installed when the job starts.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        debhelper \
        dh-python \
        fakeroot \
    && rm -rf /var/lib/apt/lists/*

# The job scripts: what runs in the container for each kind of job. Last,
# because they change most often and everything above stays cached.
COPY job-scripts /opt/job-scripts
