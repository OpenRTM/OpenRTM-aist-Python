"""SI / RC8 T-pose conversions matching the C++ ORiN2 prototype."""

from dataclasses import dataclass, field
import math


@dataclass
class CartesianPose:
    matrix: list = field(default_factory=lambda: [[1., 0., 0., 0.],
                                                [0., 1., 0., 0.],
                                                [0., 0., 1., 0.]])
    figure: int = 0


def validatePose(pose):
    r = pose.matrix
    if len(r) != 3 or any(len(row) != 4 for row in r):
        raise ValueError('Expected a 3x4 Cartesian pose')
    if not all(math.isfinite(value) for row in r for value in row):
        raise ValueError('Pose contains a non-finite value')
    for i in range(3):
        if not math.isfinite(r[i][3] * 1000.):
            raise ValueError('Position overflows millimeters')
        for j in range(3):
            dot = sum(r[k][i] * r[k][j] for k in range(3))
            if not math.isfinite(dot) or abs(dot - (1. if i == j else 0.)) > 1e-6:
                raise ValueError('Rotation matrix must be orthonormal')
    determinant = (r[0][0] * (r[1][1] * r[2][2] - r[1][2] * r[2][1])
                   - r[0][1] * (r[1][0] * r[2][2] - r[1][2] * r[2][0])
                   + r[0][2] * (r[1][0] * r[2][1] - r[1][1] * r[2][0]))
    if abs(determinant - 1.) > 1e-6:
        raise ValueError('Rotation must be right-handed')
    if not isinstance(pose.figure, int) or not (0 <= pose.figure <= 0x7fffffff or pose.figure == 0xffffffff):
        raise ValueError('structFlag must be an RC8 Fig or 0xffffffff for -1')


def toRC8Transform(pose):
    validatePose(pose)
    return ([pose.matrix[i][3] * 1000. for i in range(3)]
            + [pose.matrix[i][1] for i in range(3)]
            + [pose.matrix[i][2] for i in range(3)]
            + [-1. if pose.figure == 0xffffffff else float(pose.figure)])


def fromRC8Transform(value):
    if len(value) != 10 or not all(math.isfinite(v) for v in value):
        raise ValueError('Expected ten finite RC8 transform values')
    if value[9] < -1 or value[9] > 0x7fffffff or int(value[9]) != value[9]:
        raise ValueError('Invalid RC8 Fig')
    pose = CartesianPose(figure=0xffffffff if value[9] == -1 else int(value[9]))
    for i in range(3):
        pose.matrix[i][3], pose.matrix[i][1], pose.matrix[i][2] = value[i] / 1000., value[3+i], value[6+i]
    pose.matrix[0][0] = value[4] * value[8] - value[5] * value[7]
    pose.matrix[1][0] = value[5] * value[6] - value[3] * value[8]
    pose.matrix[2][0] = value[3] * value[7] - value[4] * value[6]
    validatePose(pose)
    return pose


def cartesianCommand(pose):
    return '@0 T(' + ','.join(format(v, '.17g') for v in toRC8Transform(pose)) + ')'


def relativeJointCommand(degrees):
    if len(degrees) != 6 or not all(math.isfinite(v) for v in degrees):
        raise ValueError('Expected six finite joint deltas')
    return '@0 ' + ','.join('(%d,%s)' % (i+1, format(v, '.17g')) for i, v in enumerate(degrees))
