# Copyright 2026 The ros2ci authors
# SPDX-License-Identifier: Apache-2.0
#
# The image that builds the tool packages: the Python packages the build
# system needs that are not ROS packages, such as catkin_pkg and colcon.
#
# A tool package is built once, and the same package serves every Ubuntu
# and Debian target, as the release tool of the real packages does it
# (ros-infrastructure/ros_release_python, which builds on Ubuntu 18.04).
# This is the oldest release such a package has to work on: what is built
# here is read by every later one, and not the other way round.
#
# Nothing here comes from a ROS package repository. The tools that write
# the packaging are this release's own.

FROM docker.io/library/ubuntu:22.04

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        build-essential \
        ca-certificates \
        debhelper \
        dh-python \
        fakeroot \
        locales \
        python3 \
        python3-all \
        python3-setuptools \
        python3-stdeb \
    && rm -rf /var/lib/apt/lists/*

RUN locale-gen en_US.UTF-8
ENV LANG=en_US.UTF-8

# The job scripts: what runs in the container for each kind of job. Last,
# because they change most often and everything above stays cached.
COPY job-scripts /opt/job-scripts
