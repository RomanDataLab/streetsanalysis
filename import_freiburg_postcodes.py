"""
Import postcodes (PLZ) of Freiburg city from OpenStreetMap using OSMnx
and save as GeoJSON.
"""

import geopandas as gpd
import osmnx as ox
from shapely.geometry import Point, Polygon

def get_freiburg_bbox():
    """Get bounding box for Freiburg city area"""
    # Approximate bounding box for Freiburg im Breisgau
    # South, West, North, East
    return (47.95, 7.75, 48.10, 7.95)

def fetch_freiburg_postcodes():
    """Fetch postcode data for Freiburg from OpenStreetMap using OSMnx"""
    
    print("Fetching postcode data from OpenStreetMap using OSMnx...")
    print("This may take a moment...")
    
    # Get bounding box for Freiburg
    bbox = get_freiburg_bbox()
    
    # Query for postal code boundaries and administrative boundaries
    # OSM uses tags like: boundary=postal_code, postal_code, addr:postcode
    tags = {
        'boundary': 'postal_code',
        'postal_code': True,
    }
    
    try:
        # Get geometries with postal code information
        # Using bbox to get all postal code boundaries in the area
        # bbox format: (north, south, west, east)
        bbox_tuple = (bbox[2], bbox[0], bbox[1], bbox[3])
        gdf = ox.features_from_bbox(bbox_tuple, tags=tags)
        
        print(f"Retrieved {len(gdf)} postal code boundaries from OSM")
        
        # Filter for entries that have postal_code information
        if 'postal_code' in gdf.columns:
            gdf = gdf[gdf['postal_code'].notna()]
            print(f"Found {len(gdf)} entries with postal codes")
        
        # If we didn't get much data, try a different approach - query by place name
        if len(gdf) == 0:
            print("Trying alternative approach: querying by place name...")
            # Get Freiburg boundary first
            try:
                freiburg_boundary = ox.geocode_to_gdf("Freiburg im Breisgau, Germany")
                if len(freiburg_boundary) > 0:
                    bounds = freiburg_boundary.total_bounds
                    # Query postal codes within Freiburg bounds
                    # bounds format: (minx, miny, maxx, maxy) -> (west, south, east, north)
                    # bbox format: (north, south, west, east)
                    bbox_tuple = (bounds[3], bounds[1], bounds[0], bounds[2])
                    gdf = ox.features_from_bbox(bbox_tuple, tags=tags)
                    if 'postal_code' in gdf.columns:
                        gdf = gdf[gdf['postal_code'].notna()]
            except Exception as e:
                print(f"Alternative approach failed: {e}")
        
        # If still no data, try querying all boundaries and filter by postal_code tag
        if len(gdf) == 0:
            print("Trying broader query for boundaries with postal codes...")
            tags_broad = {'boundary': True}
            bbox_tuple = (bbox[2], bbox[0], bbox[1], bbox[3])
            gdf_all = ox.features_from_bbox(bbox_tuple, tags=tags_broad)
            # Filter for those with postal_code
            if 'postal_code' in gdf_all.columns:
                gdf = gdf_all[gdf_all['postal_code'].notna()].copy()
                print(f"Found {len(gdf)} boundaries with postal codes")
        
        if len(gdf) == 0:
            print("Warning: No postal code boundaries found. Trying to extract from address data...")
            # Last resort: get all features and extract postal codes from addresses
            tags_addr = {'addr:postcode': True}
            bbox_tuple = (bbox[2], bbox[0], bbox[1], bbox[3])
            gdf_addr = ox.features_from_bbox(bbox_tuple, tags=tags_addr)
            if 'addr:postcode' in gdf_addr.columns:
                # Group by postal code and create points
                postal_codes = gdf_addr['addr:postcode'].dropna().unique()
                features = []
                for plz in postal_codes:
                    # Get centroid of all addresses with this postal code
                    plz_data = gdf_addr[gdf_addr['addr:postcode'] == plz]
                    if len(plz_data) > 0:
                        # Calculate centroid of all geometries for this postal code
                        plz_geom = plz_data.geometry.unary_union
                        if hasattr(plz_geom, 'centroid'):
                            centroid = plz_geom.centroid
                            features.append({
                                'geometry': Point(centroid.x, centroid.y),
                                'postal_code': plz,
                                'plz': plz,
                                'source': 'address_data'
                            })
                        elif hasattr(plz_geom, 'x') and hasattr(plz_geom, 'y'):
                            # Already a point
                            features.append({
                                'geometry': plz_geom,
                                'postal_code': plz,
                                'plz': plz,
                                'source': 'address_data'
                            })
                
                if features:
                    gdf = gpd.GeoDataFrame(features, crs='EPSG:4326')
                    print(f"Extracted {len(gdf)} postal codes from address data")
        
        if len(gdf) == 0:
            raise Exception("No postal code data found for Freiburg area")
        
        # Standardize column names
        if 'postal_code' in gdf.columns and 'plz' not in gdf.columns:
            gdf['plz'] = gdf['postal_code']
        elif 'addr:postcode' in gdf.columns and 'plz' not in gdf.columns:
            gdf['plz'] = gdf['addr:postcode']
        
        # Add geo_point_2d column (centroid coordinates) if geometry exists
        if 'geometry' in gdf.columns:
            def format_coords(geom):
                try:
                    if hasattr(geom, 'centroid'):
                        centroid = geom.centroid
                    else:
                        centroid = geom
                    return f"{centroid.y:.6f}, {centroid.x:.6f}"
                except:
                    return None
            gdf['geo_point_2d'] = gdf.geometry.apply(format_coords)
        
        print(f"Found {len(gdf)} postal codes for Freiburg area")
        
        return gdf
        
    except Exception as e:
        raise Exception(f"Error fetching data from OSM: {e}")

def main():
    try:
        # Fetch postcode data
        gdf = fetch_freiburg_postcodes()
        
        if gdf is None or len(gdf) == 0:
            print("No postcode data found for Freiburg!")
            return
        
        print(f"\nRetrieved {len(gdf)} postcodes for Freiburg")
        
        # Show columns
        print("\n" + "="*60)
        print("COLUMNS IN THE DATASET:")
        print("="*60)
        for i, col in enumerate(gdf.columns, 1):
            non_null_count = gdf[col].notna().sum()
            dtype = str(gdf[col].dtype)
            print(f"{i:2d}. {col:30s} | Type: {dtype:15s} | Non-null: {non_null_count:6d}")
        
        print("\n" + "="*60)
        print(f"Total columns: {len(gdf.columns)}")
        print(f"Total features: {len(gdf)}")
        print("="*60)
        
        # Show postcodes and coordinates
        if "plz" in gdf.columns and "geo_point_2d" in gdf.columns:
            print("\nPostcodes and coordinates:")
            print(gdf[["plz", "geo_point_2d"]])
        
        # Save as GeoJSON
        output_file = "freiburg_postcodes.geojson"
        gdf.to_file(output_file, driver='GeoJSON')
        
        print(f"\nGeoJSON saved to: {output_file}")
        print(f"Total postcodes: {len(gdf)}")
        
        # Show unique postcodes
        if "plz" in gdf.columns:
            print(f"\nUnique postcodes: {sorted(gdf['plz'].unique())}")
        
    except ImportError as e:
        print(f"\nError: Missing required package - {e}")
        print("\nPlease install required packages:")
        print("  pip install geopandas osmnx")
    except Exception as e:
        print(f"\nError: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    main()

