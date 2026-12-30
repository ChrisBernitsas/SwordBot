"""Static known-map scenarios and an optional terrain-aware sparring adapter."""

from dataclasses import replace
from math import cos, radians, sin

from physics.terrain import BlockVolume, Platform, Terrain, bridge_arena


def terrain_stage(job, stage):
    if stage == "platform":
        world = Terrain(platforms=(Platform(-7,-8,8,9),))
        feet = ((.5,4.,-4.),(.5,4.,4.))
    elif stage in ("bridge","ledge","wall"):
        world = bridge_arena(width=(1,2,3)[job.seed%3],length=8,room=6)
        feet = ((.5,4.,-2.5),(.5,4.,10.5))
        if stage == "ledge":
            world = replace(world,blocks=(BlockVolume((-3,4,8),(3,5,14)),))
            feet = feet[0],(.5,5.,10.5)
        elif stage == "wall":
            world = replace(world,blocks=(BlockVolume((0,4,10),(1,6,11)),))
            feet = feet[0],(.5,4.,11.5)
    else:
        raise ValueError(f"unknown terrain stage {stage}")
    return world, feet


def guard_edges(world, control):
    """Reference opponent using only a fully loaded local map and current pose."""
    def act(observation):
        action = control(observation)
        own = observation.own
        motion = own.movement
        keys = action.movement
        forward = int(keys.forward)-int(keys.back)
        strafe = int(keys.left)-int(keys.right)
        if not motion.on_ground or not (forward or strafe):
            return action
        yaw = radians(own.yaw if action.yaw is None else action.yaw)
        dx = (-forward*sin(yaw)+strafe*cos(yaw))*.45
        dz = (forward*cos(yaw)+strafe*sin(yaw))*.45
        # Use the actual body support geometry projected less than a block ahead.
        support = world.move(motion.position,(dx,-.04,dz))
        origin = world.move((motion.position[0]+dx,motion.position[1],motion.position[2]+dz),(0.,-.12,0.))
        if not origin.clipped_y or support.clipped_x or support.clipped_z:
            return replace(action,movement=replace(keys,sneak=True,sprint=False,jump=False))
        return action
    return act
