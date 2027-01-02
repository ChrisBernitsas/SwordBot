"""Offline diagnostic steering opponent using a bounded client support view."""

from dataclasses import replace
from itertools import product
from math import cos, hypot, radians, sin


class KnockbackRedirect:
    def __init__(self, base, supported, *, redirect=True):
        self.base = base
        self.supported = supported
        self.redirect = redirect

    def act(self, obs):
        action = self.base(obs)
        m = obs.own.movement
        x, y, z = m.position
        vx, _, vz = m.velocity
        yaw = radians(obs.own.yaw if action.yaw is None else action.yaw)
        sine, cosine = sin(yaw), cos(yaw)
        keys = action.movement
        original = int(keys.forward)-int(keys.back), int(keys.left)-int(keys.right)

        def direction(forward, lateral):
            norm = max(1., hypot(forward, lateral))
            return (-forward*sine+lateral*cosine)/norm, (forward*cosine+lateral*sine)/norm

        def support(dx, dz):
            return max(abs(dx), abs(dz)) <= 4 and self.supported(x+dx, y, z+dz)

        # The stationary baseline uses the same guard and base fighter.
        dx, dz = direction(*original)
        safe = support(.65*dx, .65*dz)
        drift_safe = support(2.5*vx, 2.5*vz) and support(4*vx, 4*vz)
        if safe and (drift_safe or not self.redirect):
            return action
        if not self.redirect:
            return replace(action, movement=replace(keys, sneak=m.on_ground, jump=False, sprint=False))

        def score(keys):
            ux, uz = direction(*keys)
            # Estimate which candidate points toward support while opposing current drift.
            projection = sum(weight*support(vx*t+ux*step, vz*t+uz*step)
                             for t, step, weight in ((1,.45,3), (2,1.,2), (3,1.5,1)))
            return projection, support(ux, uz), -(ux*vx+uz*vz), keys == original

        f, s = max(product((-1, 0, 1), repeat=2), key=score)
        shifted = replace(keys, forward=f>0, back=f<0, left=s>0, right=s<0,
                          jump=False, sneak=m.on_ground and not (f or s),
                          sprint=f>0 and keys.sprint)
        return replace(action, movement=shifted)
