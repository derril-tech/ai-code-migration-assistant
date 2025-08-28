import { IsString, IsObject, IsUUID } from 'class-validator';
import { ApiProperty } from '@nestjs/swagger';

export class CreatePlanDto {
    @ApiProperty({
        description: 'Project ID to create plan for',
        example: '123e4567-e89b-12d3-a456-426614174000'
    })
    @IsUUID()
    projectId: string;

    @ApiProperty({
        description: 'Target technology stack',
        example: {
            python: '3.12',
            node: '20',
            typescript: true
        }
    })
    @IsObject()
    targetStack: Record<string, any>;
}
