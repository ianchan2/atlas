"""Prepare homogeneous byte routes before arming or queuing on a clean boot."""
from atlas_host import NAMES,boot_stream,route

def chains(image,*paths):
    """An exclusive, empty fabric is a precondition. Stop if any ACK is unknown or refused."""
    boot_stream(image)
    sizes=dict(zip(NAMES,image[2:5].hex()))
    used=set()
    commands=[]
    for path in paths:
        if not isinstance(path,str) or len(path)<2 or any(ch not in NAMES for ch in path):
            raise ValueError("pass each path as 2–6 uppercase lane names")
        if len(set(path))!=len(path) or not used.isdisjoint(path):
            raise ValueError("use disjoint open paths only")
        if len({sizes[ch] for ch in path})!=1:
            raise ValueError("changing record widths requires explicit reassembly")
        used.update(path)
        commands.extend(route(v,u) for u,v in zip(path,path[1:]))
    return tuple(commands)
