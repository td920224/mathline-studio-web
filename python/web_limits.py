"""Web-specific limits; desktop engine constants remain unchanged."""
PROFILES = {
    'tablet': {'budget':2500,'size':850,'colors':128,'file_mib':8,'source_pixels':12_000_000,'batch':1,'batch_mib':8},
    'student': {'budget':5000,'size':1200,'colors':256,'file_mib':12,'source_pixels':16_000_000,'batch':4,'batch_mib':24},
    'research': {'budget':50000,'size':3200,'colors':4096,'file_mib':32,'source_pixels':48_000_000,'batch':8,'batch_mib':64},
}
GLOBAL = {'json_mib':96,'vertices':3_000_000,'png_pixels':48_000_000,'png_side':8192,'batch_output_mib':96}
